//! LUKS root volumes with a TPM2 key slot.
//!
//! Shim measures its state into PCR 7; systemd-boot does not. A move from
//! shim to systemd-boot can therefore make an existing TPM2 key slot unusable
//! until the user enrolls it again. Only a slot bound to PCR 7 is affected.
//! Parsing stays separate from command I/O.

use serde_json::Value;
use std::process::{Command, Output};

/// A LUKS device with one or more systemd TPM2 token PCR policies.
#[derive(Clone, Debug, serde::Serialize)]
pub struct Tpm2UnlockedLuks {
    pub device: String,
    /// One PCR set per systemd TPM2 token. `None` means the token's policy
    /// could not be read from the LUKS metadata.
    pub pcr_sets: Vec<Option<Vec<u64>>>,
}

impl Tpm2UnlockedLuks {
    /// Whether a PCR 7 change may require the token to be enrolled again.
    pub fn may_need_reenrolling(&self) -> bool {
        self.pcr_sets.is_empty()
            || self
                .pcr_sets
                .iter()
                .any(|pcrs| pcrs.as_ref().is_none_or(|pcrs| pcrs.contains(&7)))
    }

    /// PCR sets known to include PCR 7, formatted as `0+7` for enrollment.
    pub fn pcr7_bindings(&self) -> Vec<String> {
        self.pcr_sets
            .iter()
            .filter_map(Option::as_ref)
            .filter(|pcrs| pcrs.contains(&7))
            .map(|pcrs| {
                pcrs.iter()
                    .map(u64::to_string)
                    .collect::<Vec<_>>()
                    .join("+")
            })
            .collect()
    }
}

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

/// PCR policies from systemd TPM2 tokens in `luksDump` JSON. Missing or
/// malformed `tpm2-pcrs` values stay `None` so callers can report uncertainty.
pub fn tpm2_pcr_sets(luks_json: &str) -> Vec<Option<Vec<u64>>> {
    let Ok(value) = serde_json::from_str::<Value>(luks_json) else {
        return Vec::new();
    };
    let Some(tokens) = value.get("tokens").and_then(Value::as_object) else {
        return Vec::new();
    };

    tokens
        .values()
        .filter(|token| token.get("type").and_then(Value::as_str) == Some("systemd-tpm2"))
        .map(|token| {
            token
                .get("tpm2-pcrs")
                .and_then(Value::as_array)
                .and_then(|pcrs| pcrs.iter().map(Value::as_u64).collect::<Option<Vec<_>>>())
        })
        .collect()
}

/// The LUKS devices below `/sysroot` that have a TPM2 key slot.
pub fn gather() -> Vec<Tpm2UnlockedLuks> {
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
            let luks_json = String::from_utf8_lossy(&output.stdout);
            has_tpm2_token(&luks_json).then(|| Tpm2UnlockedLuks {
                device,
                pcr_sets: tpm2_pcr_sets(&luks_json),
            })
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

    #[test]
    fn reads_pcr_sets_and_flags_only_pcr7_bindings() {
        let cases: [(&str, Vec<Option<Vec<u64>>>, bool); 6] = [
            (
                r#"{"tokens":{"0":{"type":"systemd-tpm2","tpm2-pcrs":[0,7]}}}"#,
                vec![Some(vec![0, 7])],
                true,
            ),
            (
                r#"{"tokens":{"0":{"type":"systemd-tpm2","tpm2-pcrs":[0,2]}}}"#,
                vec![Some(vec![0, 2])],
                false,
            ),
            (
                r#"{"tokens":{"0":{"type":"systemd-tpm2"}}}"#,
                vec![None],
                true,
            ),
            (
                r#"{"tokens":{"0":{"type":"systemd-tpm2","tpm2-pcrs":["x"]}}}"#,
                vec![None],
                true,
            ),
            (r#"{"tokens":{"0":{"type":"systemd-fido2"}}}"#, vec![], true),
            (
                r#"{"tokens":{"0":{"type":"systemd-tpm2","tpm2-pcrs":[0,7]},"1":{"type":"systemd-tpm2","tpm2-pcrs":[0,2]}}}"#,
                vec![Some(vec![0, 7]), Some(vec![0, 2])],
                true,
            ),
        ];

        for (input, expected, needs_reenrolling) in cases {
            let pcr_sets = tpm2_pcr_sets(input);
            assert_eq!(pcr_sets, expected, "{input}");
            let luks = Tpm2UnlockedLuks {
                device: "/dev/vda3".into(),
                pcr_sets,
            };
            assert_eq!(luks.may_need_reenrolling(), needs_reenrolling, "{input}");
        }
    }
}
