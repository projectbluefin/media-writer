//! LUKS root volumes with a TPM2 key slot.
//!
//! Shim measures its state into PCR 7; systemd-boot does not. A move from
//! shim to systemd-boot can therefore make an existing TPM2 key slot unusable
//! until the user enrolls it again. Parsing stays separate from command I/O.

use std::process::{Command, Output};

/// The LUKS devices in `lsblk -l -n -s -p -o NAME,TYPE <source>` output.
/// With `-s`, the line after a `crypt` mapping is its backing LUKS device.
pub fn luks_devices_below(lsblk_list: &str) -> Vec<String> {
    let rows: Vec<(&str, &str)> = lsblk_list
        .lines()
        .filter_map(|line| {
            let mut fields = line.split_whitespace();
            Some((fields.next()?, fields.next()?))
        })
        .collect();

    rows.windows(2)
        .filter(|pair| pair[0].1 == "crypt")
        .map(|pair| pair[1].0.to_string())
        .collect()
}

/// Whether `cryptsetup luksDump --dump-json-metadata` output has a
/// `systemd-tpm2` token.
pub fn has_tpm2_token(luks_json: &str) -> bool {
    let Ok(value) = serde_json::from_str::<serde_json::Value>(luks_json) else {
        return false;
    };

    value
        .get("tokens")
        .and_then(serde_json::Value::as_object)
        .is_some_and(|tokens| {
            tokens.values().any(|token| {
                token.get("type").and_then(serde_json::Value::as_str) == Some("systemd-tpm2")
            })
        })
}

/// The LUKS devices below `/sysroot` that have a TPM2 key slot.
pub fn gather() -> Vec<String> {
    let Some(findmnt) = command_output(
        Command::new("findmnt").args(["-n", "-o", "SOURCE", "/sysroot"]),
        "findmnt /sysroot",
    ) else {
        return Vec::new();
    };
    let source = String::from_utf8_lossy(&findmnt.stdout);
    let source = source.trim();
    let device = source.split_once('[').map_or(source, |(device, _)| device);
    if device.is_empty() {
        eprintln!("WARNING: findmnt returned no source for /sysroot; TPM unlock was not checked");
        return Vec::new();
    }

    let Some(lsblk) = command_output(
        Command::new("lsblk").args(["-l", "-n", "-s", "-p", "-o", "NAME,TYPE", device]),
        "lsblk for /sysroot",
    ) else {
        return Vec::new();
    };

    luks_devices_below(&String::from_utf8_lossy(&lsblk.stdout))
        .into_iter()
        .filter_map(|device| {
            let output = command_output(
                Command::new("cryptsetup").args([
                    "luksDump",
                    "--dump-json-metadata",
                    device.as_str(),
                ]),
                "cryptsetup LUKS metadata",
            )?;
            has_tpm2_token(&String::from_utf8_lossy(&output.stdout)).then_some(device)
        })
        .collect()
}

fn command_output(command: &mut Command, description: &str) -> Option<Output> {
    match command.output() {
        Ok(output) if output.status.success() => Some(output),
        Ok(output) => {
            eprintln!("WARNING: {description} exited with {}", output.status);
            None
        }
        Err(error) => {
            eprintln!("WARNING: could not run {description}: {error}");
            None
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finds_luks_devices_below_crypt_mappings() {
        let cases: [(&str, &[&str]); 4] = [
            (
                "/dev/mapper/luks-1 crypt\n/dev/vda3 part\n/dev/vda disk\n",
                &["/dev/vda3"],
            ),
            (
                "/dev/mapper/vg-root lvm\n/dev/mapper/luks-1 crypt\n/dev/nvme0n1p3 part\n/dev/nvme0n1 disk\n",
                &["/dev/nvme0n1p3"],
            ),
            ("/dev/vda3 part\n/dev/vda disk\n", &[]),
            ("", &[]),
        ];

        for (input, expected) in cases {
            assert_eq!(luks_devices_below(input), expected, "{input}");
        }
    }

    #[test]
    fn recognizes_only_systemd_tpm2_tokens() {
        let cases = [
            (r#"{"tokens":{"0":{"type":"systemd-tpm2"}}}"#, true),
            (r#"{"tokens":{"0":{"type":"systemd-fido2"}}}"#, false),
            (r#"{"tokens":{}}"#, false),
            ("not json", false),
        ];

        for (input, expected) in cases {
            assert_eq!(has_tpm2_token(input), expected, "{input}");
        }
    }
}
