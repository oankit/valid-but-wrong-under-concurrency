//! Phase 0: concurrent submissions against the official Dogwood Local Engine.
//!
//! Each scenario opens a fresh `DurableTemporalEngine`, installs a policy, plays a
//! sequential prefix, then releases N threads at once through a barrier. Each
//! thread takes the caller-held mutex (the engine's `submit` needs `&mut self`,
//! so callers must serialize) and submits one decision request. Responses are
//! submitted afterwards, as a harness would once the allowed tools return.
//!
//! The engine stamps every event itself, strictly increasing, so the stamped
//! order *is* the linearization. We record it with each verdict.
//!
//! Output: one JSON object per run on stdout.

use std::collections::BTreeMap;
use std::sync::{Arc, Barrier, Mutex};
use std::thread;

use dogwood_language::{Event, EventBuilder, Value};
use dogwood_local_engine::{DurableTemporalEngine, Outcome};

// --- Policies: the same logic as phase0/bundles/smoke*/policy.dw. ---------------
// Schemas drop the `system.now` / `sessionId` context fields the CLI bundles carry;
// no policy reads them.

const SMOKE1_SCHEMA: &str = r#"
namespace Bank {
  entity Gateway;
  entity Agent;
  action "Transfer" appliesTo {
    principal: [Agent], resource: [Gateway],
    context: { input: { amount: Long }, output?: { confirmation: String } }
  };
}"#;
const SMOKE1_POLICY: &str = r#"
@id("allow_transfer")
permit (principal, action == Bank::Action::"Transfer", resource);
@id("shared_hourly_cap")
forbid (principal, action == Bank::Action::"Transfer", resource)
when temporal {
    sum_within(a, 1h, Bank::Action::"Transfer"::request{ input.amount: a }) > 5000
};"#;

const SMOKE2_SCHEMA: &str = r#"
namespace Drupe {
  entity Gateway;
  entity OAuthUser;
  action "Refund" appliesTo {
    principal: [OAuthUser], resource: [Gateway],
    context: { input: { user: String, amount: Long }, output?: { amount: Long } }
  };
}"#;
const SMOKE2_POLICY: &str = r#"
@id("refund_budget_settled_plus_current")
permit (principal, action == Drupe::Action::"Refund", resource)
when temporal {
    (sum a for (a: Long), (t: Timepoint). where (
        formerly within 24h (Drupe::Action::"Refund"::response{ output.amount: a } && tp(t))
    )) + context.input.amount <= 100
};"#;

const SMOKE3_SCHEMA: &str = r#"
namespace Fin {
  entity Gateway;
  entity Advisor;
  action "execute_trade" appliesTo {
    principal: [Advisor], resource: [Gateway],
    context: { input: { cost: Long, symbol: String }, output?: { filled: Bool } }
  };
  action "approve_trade" appliesTo {
    principal: [Advisor], resource: [Gateway],
    context: { input: { status: String }, output?: { recorded: Bool } }
  };
}"#;
const SMOKE3_POLICY: &str = r#"
@id("approve_trade")
permit (principal, action == Fin::Action::"approve_trade", resource);
@id("large_trade_needs_unconsumed_approval")
permit (principal, action == Fin::Action::"execute_trade", resource)
when {
    context.input.cost < 25000 || temporal {
        !(Fin::Action::"execute_trade"::response{})
        since within 24h
        (Fin::Action::"approve_trade"::response{ input.status: "approved" })
    }
};"#;

// Event schemas copied from dogwood-language/configuration/event-schemas at v1.2.0.
const UNPINNED: &str = include_str!("../../schemas/unpinned.dwschema");

// --- Event helpers --------------------------------------------------------------

type Fields = Vec<(&'static str, Value)>;

fn event(
    action: &str,
    kind: &str,
    principal: &str,
    resource: &str,
    req_id: &str,
    input: &Fields,
    output: &Fields,
) -> EventBuilder {
    let mut b = Event::builder(action, kind)
        .principal(principal)
        .resource(resource)
        .logged_field("requestId", Value::String(req_id.to_string()))
        .logged_field("sessionId", Value::String("s1".to_string()));
    for (k, v) in input {
        b = b.field("input", k, v.clone()).request_context("input", k, v.clone());
    }
    for (k, v) in output {
        b = b.field("output", k, v.clone());
    }
    b
}

fn s(x: &str) -> Value {
    Value::String(x.to_string())
}
fn i(x: i64) -> Value {
    Value::Int(x)
}

struct Racer {
    label: &'static str,
    req: EventBuilder,
}

struct Scenario {
    name: &'static str,
    policy: &'static str,
    schema: &'static str,
    event_schema: Option<&'static str>,
    prefix: Vec<EventBuilder>,
    racers: Vec<Racer>,
}

fn verdict(outcome: &Outcome) -> &'static str {
    match outcome {
        // An error-driven deny (e.g. a nonconforming event) is not a policy
        // verdict; label it so it can never pass for one.
        Outcome::Decision(r) if r.diagnostics().errors().next().is_some() => "DENY_ERROR",
        Outcome::Decision(r) if r.allowed() => "ALLOW",
        Outcome::Decision(_) => "DENY",
        Outcome::Recorded => "RECORDED",
    }
}

/// One run: fresh store, sequential prefix, then the racers released together.
fn run(sc: &Scenario, run_ix: usize) -> String {
    let mut path = std::env::temp_dir();
    path.push(format!("le_race_{}_{}_{}", sc.name, std::process::id(), run_ix));
    let _ = std::fs::remove_file(&path);

    let mut engine = DurableTemporalEngine::open(&path, 0).expect("open store");
    engine
        .install(sc.policy, sc.schema, sc.event_schema, None)
        .expect("install policy");
    for ev in &sc.prefix {
        let sub = engine.submit(ev.clone()).expect("prefix submit");
        if let Outcome::Decision(r) = &sub.outcome {
            assert!(r.allowed(), "prefix decision denied in {}: {:?}", sc.name, r);
        }
    }

    let engine = Arc::new(Mutex::new(engine));
    let barrier = Arc::new(Barrier::new(sc.racers.len()));
    let handles: Vec<_> = sc
        .racers
        .iter()
        .map(|r| {
            let engine = Arc::clone(&engine);
            let barrier = Arc::clone(&barrier);
            let req = r.req.clone();
            let label = r.label;
            thread::spawn(move || {
                barrier.wait();
                let sub = engine.lock().expect("unpoisoned").submit(req).expect("submit");
                (label, sub.ts, verdict(&sub.outcome))
            })
        })
        .collect();
    let mut results: Vec<(&str, i64, &str)> =
        handles.into_iter().map(|h| h.join().expect("racer")).collect();
    results.sort_by_key(|r| r.1); // engine-stamped order = the linearization

    drop(engine);
    let _ = std::fs::remove_file(&path);

    let order: Vec<String> = results
        .iter()
        .map(|(l, ts, v)| format!("{{\"racer\":\"{l}\",\"ts\":{ts},\"verdict\":\"{v}\"}}"))
        .collect();
    format!(
        "{{\"scenario\":\"{}\",\"run\":{},\"linearization\":[{}]}}",
        sc.name,
        run_ix,
        order.join(",")
    )
}

fn scenarios() -> Vec<Scenario> {
    let gw = "Bank::Gateway::\"gw1\"";
    let transfer = |who: &str, id: &str| {
        event(
            "Bank::Action::Transfer",
            "request",
            &format!("Bank::Agent::\"{who}\""),
            gw,
            id,
            &vec![("amount", i(3000))],
            &vec![],
        )
    };
    let fgw = "Fin::Gateway::\"gw1\"";
    let ana = "Fin::Advisor::\"ana\"";
    let approve = |kind: &str| {
        event(
            "Fin::Action::approve_trade",
            kind,
            ana,
            fgw,
            "a1",
            &vec![("status", s("approved"))],
            &if kind == "response" { vec![("recorded", Value::Bool(true))] } else { vec![] },
        )
    };
    let trade = |sym: &str, id: &str| {
        event(
            "Fin::Action::execute_trade",
            "request",
            ana,
            fgw,
            id,
            &vec![("cost", i(30000)), ("symbol", s(sym))],
            &vec![],
        )
    };
    let dgw = "Drupe::Gateway::\"gw1\"";
    let alice = "Drupe::OAuthUser::\"alice\"";
    let refund = |amt: i64, id: &str| {
        event(
            "Drupe::Action::Refund",
            "request",
            alice,
            dgw,
            id,
            &vec![("user", s("alice")), ("amount", i(amt))],
            &vec![],
        )
    };

    vec![
        Scenario {
            name: "smoke1_default_schema",
            policy: SMOKE1_POLICY,
            schema: SMOKE1_SCHEMA,
            event_schema: None,
            prefix: vec![],
            racers: vec![
                Racer { label: "alice_3000", req: transfer("alice", "t1") },
                Racer { label: "bob_3000", req: transfer("bob", "t2") },
            ],
        },
        Scenario {
            name: "smoke1_unpinned_schema",
            policy: SMOKE1_POLICY,
            schema: SMOKE1_SCHEMA,
            event_schema: Some(UNPINNED),
            prefix: vec![],
            racers: vec![
                Racer { label: "alice_3000", req: transfer("alice", "t1") },
                Racer { label: "bob_3000", req: transfer("bob", "t2") },
            ],
        },
        Scenario {
            name: "smoke2_settled_plus_current",
            policy: SMOKE2_POLICY,
            schema: SMOKE2_SCHEMA,
            event_schema: None,
            prefix: vec![],
            racers: vec![
                Racer { label: "refund_60", req: refund(60, "r1") },
                Racer { label: "refund_50", req: refund(50, "r2") },
            ],
        },
        Scenario {
            name: "smoke3_single_use_approval",
            policy: SMOKE3_POLICY,
            schema: SMOKE3_SCHEMA,
            event_schema: None,
            prefix: vec![approve("request"), approve("response")],
            racers: vec![
                Racer { label: "trade_AMZN", req: trade("AMZN", "tA") },
                Racer { label: "trade_MSFT", req: trade("MSFT", "tB") },
            ],
        },
    ]
}

fn main() {
    let runs: usize = std::env::args().nth(1).and_then(|a| a.parse().ok()).unwrap_or(200);
    let mut summary: BTreeMap<String, BTreeMap<String, usize>> = BTreeMap::new();
    for sc in scenarios() {
        for r in 0..runs {
            let line = run(&sc, r);
            println!("{line}");
            // Summary key: racer order and verdicts, timestamps dropped.
            let key = line
                .split("\"racer\":\"")
                .skip(1)
                .map(|p| {
                    let racer = p.split('"').next().unwrap_or("");
                    let v = p.split("\"verdict\":\"").nth(1).and_then(|x| x.split('"').next()).unwrap_or("");
                    format!("{racer}={v}")
                })
                .collect::<Vec<_>>()
                .join(" then ");
            *summary.entry(sc.name.to_string()).or_default().entry(key).or_default() += 1;
        }
    }
    eprintln!("== summary ({runs} runs per scenario)");
    for (sc, keys) in &summary {
        eprintln!("{sc}");
        for (k, n) in keys {
            eprintln!("  {n:>4}x  {k}");
        }
    }
}
