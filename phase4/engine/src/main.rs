//! dw-serve: decide Dogwood events one trace line at a time.
//!
//! Protocol: one JSON object per line on stdin, one JSON reply per line on stdout.
//!   {"op":"load","policy":"...","schema":"...","event_schema":"..."|null}
//!       -> {"ok":true} | {"ok":false,"error":"..."}
//!       Lowers the policy set (as `dogwood replay` does) and starts a fresh history.
//!   {"op":"validate","policy":"...","schema":"...","event_schema":"..."|null}
//!       -> {"ok":true,"passed":bool,"errors":[...],"warnings":[...]}  as `dogwood validate`
//!   {"op":"reset"}          -> {"ok":true}   fresh history, same policy set
//!   {"op":"event","line":"@<t> scope(...) ...::<kind>(...)"}
//!       -> {"ok":true,"verdict":"ALLOW"|"DENY"|null,"errors":[...],"rejected":null|"..."}
//!       verdict is null for history-only kinds (response, error).
//!
//! Semantics are those of the pinned Dogwood v1.2.0 crates: lower_for_authorizer,
//! Authorizer::submit, parse_trace. The same loop as dogwood_ops::ops::replay_trace.

use std::io::{self, BufRead, Write};

use dogwood_language::{parse_trace, Authorizer, Decision, LoweredPolicySet};
use dogwood_ops::ops::{lower_for_authorizer, validate_policies, SchemaInputs};
use serde_json::{json, Value};

struct State {
    lowered: LoweredPolicySet,
    authorizer: Authorizer,
}

fn reply(out: &mut impl Write, v: Value) {
    writeln!(out, "{v}").expect("stdout");
    out.flush().expect("flush");
}

fn main() {
    let stdin = io::stdin();
    let mut out = io::stdout().lock();
    let mut state: Option<State> = None;
    for line in stdin.lock().lines() {
        let line = line.expect("stdin");
        if line.trim().is_empty() {
            continue;
        }
        let msg: Value = match serde_json::from_str(&line) {
            Ok(v) => v,
            Err(e) => {
                reply(&mut out, json!({"ok": false, "error": format!("bad json: {e}")}));
                continue;
            }
        };
        match msg["op"].as_str() {
            Some("load") => {
                let policy = msg["policy"].as_str().unwrap_or_default();
                let schema = msg["schema"].as_str().unwrap_or_default();
                let inputs = SchemaInputs { event_schema: msg["event_schema"].as_str(), providers: None, macros: None };
                match lower_for_authorizer(policy, &inputs, schema) {
                    Ok(lowered) => {
                        let authorizer = Authorizer::new(lowered.clone());
                        state = Some(State { lowered, authorizer });
                        reply(&mut out, json!({"ok": true}));
                    }
                    Err(e) => reply(&mut out, json!({"ok": false, "error": format!("{e:?}")})),
                }
            }
            Some("validate") => {
                // Same check as `dogwood validate`: lower, then type-check.
                let policy = msg["policy"].as_str().unwrap_or_default();
                let schema = msg["schema"].as_str().unwrap_or_default();
                let inputs = SchemaInputs { event_schema: msg["event_schema"].as_str(), providers: None, macros: None };
                match validate_policies(policy, &inputs, schema) {
                    Ok(rep) => {
                        let errs: Vec<String> = rep.errors.iter().map(|d| d.message.clone()).collect();
                        let warns: Vec<String> = rep.warnings.iter().map(|d| d.message.clone()).collect();
                        reply(&mut out, json!({"ok": true, "passed": rep.passed, "errors": errs, "warnings": warns}));
                    }
                    Err(e) => reply(&mut out, json!({"ok": true, "passed": false, "errors": [format!("{e:?}")], "warnings": []})),
                }
            }
            Some("reset") => match state.as_mut() {
                Some(s) => {
                    s.authorizer = Authorizer::new(s.lowered.clone());
                    reply(&mut out, json!({"ok": true}));
                }
                None => reply(&mut out, json!({"ok": false, "error": "no policy loaded"})),
            },
            Some("event") => {
                let Some(s) = state.as_mut() else {
                    reply(&mut out, json!({"ok": false, "error": "no policy loaded"}));
                    continue;
                };
                let events = match parse_trace(msg["line"].as_str().unwrap_or_default()) {
                    Ok(ev) if ev.len() == 1 => ev,
                    Ok(ev) => {
                        reply(&mut out, json!({"ok": false, "error": format!("expected one event, got {}", ev.len())}));
                        continue;
                    }
                    Err(e) => {
                        reply(&mut out, json!({"ok": false, "error": format!("parse: {e:?}")}));
                        continue;
                    }
                };
                match s.authorizer.submit(&events[0]) {
                    Ok(Some(resp)) => {
                        let v = if resp.decision() == Decision::Allow { "ALLOW" } else { "DENY" };
                        let errors: Vec<String> = resp.diagnostics().errors().map(str::to_string).collect();
                        reply(&mut out, json!({"ok": true, "verdict": v, "errors": errors, "rejected": null}));
                    }
                    Ok(None) => reply(&mut out, json!({"ok": true, "verdict": null, "errors": [], "rejected": null})),
                    Err(rej) => reply(&mut out, json!({"ok": true, "verdict": null, "errors": [], "rejected": rej.to_string()})),
                }
            }
            _ => reply(&mut out, json!({"ok": false, "error": "unknown op"})),
        }
    }
}
