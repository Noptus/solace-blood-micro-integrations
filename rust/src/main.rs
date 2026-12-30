use serde::Deserialize;
use serde_json::{Map, Value};
use std::error::Error;
use std::fs;
use std::io::{self, BufRead, Write};
use std::time::{Duration, Instant};

type Res<T> = Result<T, Box<dyn Error>>;
#[derive(Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
enum Op {
    Copy,
    Trim,
    Count,
    Pluck,
    Sum,
    Topic,
}
#[derive(Deserialize)]
struct Rule {
    source: String,
    target: String,
    op: Op,
    arg: String,
}

enum Segment {
    Literal(String),
    Field(Vec<String>),
}
struct Step {
    source: Vec<String>,
    target: Vec<String>,
    op: Op,
    arg: String,
    segments: Vec<Segment>,
}

fn path(s: &str) -> Vec<String> {
    s.split('.').map(str::to_owned).collect()
}
fn compile_plan(text: &str) -> Res<Vec<Step>> {
    let rules: Vec<Rule> = serde_json::from_str(text)?;
    Ok(rules
        .into_iter()
        .map(|r| {
            let segments = if r.op == Op::Topic {
                r.source
                    .split('/')
                    .map(|s| match s.strip_prefix('@') {
                        Some(key) => Segment::Field(path(key)),
                        None => Segment::Literal(s.to_owned()),
                    })
                    .collect()
            } else {
                Vec::new()
            };
            Step {
                source: path(&r.source),
                target: path(&r.target),
                op: r.op,
                arg: r.arg,
                segments,
            }
        })
        .collect())
}
fn get<'a>(mut v: &'a Value, path: &[String]) -> Res<&'a Value> {
    for k in path {
        v = if v.is_array() {
            v.get(k.parse::<usize>()?)
        } else {
            v.get(k)
        }
        .ok_or("missing path")?;
    }
    Ok(v)
}
fn eval(s: &Step, input: &Value) -> Res<Value> {
    if s.op == Op::Topic {
        let mut topic = String::new();
        for seg in &s.segments {
            if !topic.is_empty() {
                topic.push('/');
            }
            let token = match seg {
                Segment::Literal(l) => l,
                Segment::Field(k) => get(input, k)?.as_str().ok_or("expected topic segment")?,
            };
            topic.push_str(token);
        }
        return Ok(Value::String(topic));
    }
    let v = get(input, &s.source)?;
    Ok(match s.op {
        Op::Copy => v.clone(),
        Op::Trim => Value::String(v.as_str().ok_or("expected string")?.trim().to_owned()),
        Op::Count => Value::from(v.as_array().ok_or("expected array")?.len()),
        Op::Pluck => {
            let a = v.as_array().ok_or("expected array")?;
            let mut projected = Vec::with_capacity(a.len());
            for item in a {
                projected.push(item.get(&s.arg).ok_or("missing field")?.clone());
            }
            Value::Array(projected)
        }
        Op::Sum => {
            let mut total = 0_u64;
            for item in v.as_array().ok_or("expected array")? {
                total = total
                    .checked_add(item[&s.arg].as_u64().ok_or("expected unsigned number")?)
                    .ok_or("overflow")?;
            }
            Value::from(total)
        }
        Op::Topic => unreachable!(),
    })
}
fn apply(plan: &[Step], line: &str) -> Res<String> {
    let input: Value = serde_json::from_str(line)?;
    let mut output = Value::Object(Map::new());
    for step in plan {
        let mut slot = &mut output;
        for key in &step.target {
            slot = &mut slot[key];
        }
        *slot = eval(step, &input)?;
    }
    Ok(serde_json::to_string(&output)?)
}
fn window(plan: &[Step], rows: &[&str], duration: Duration) -> Res<(usize, u128, usize)> {
    let (mut n, mut check) = (0, 0);
    let start = Instant::now();
    loop {
        for _ in 0..64 {
            let out = apply(plan, rows[n % rows.len()])?;
            check += out.len() + out.as_bytes()[out.len() / 2] as usize;
            n += 1;
        }
        let elapsed = start.elapsed();
        if elapsed >= duration {
            return Ok((n, elapsed.as_nanos(), check));
        }
    }
}
#[cfg(feature = "solace")]
mod broker;

fn main() -> Res<()> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let plan = compile_plan(&fs::read_to_string(&args[0])?)?;
    #[cfg(feature = "solace")]
    if args.get(1).map(String::as_str) == Some("--mi") {
        return broker::run(&plan, &args[2..]);
    }
    if args.len() == 1 {
        let mut out = io::stdout().lock();
        for row in io::stdin().lock().lines() {
            writeln!(out, "{}", apply(&plan, &row?)?)?;
            out.flush()?;
        }
        return Ok(());
    }
    let data = fs::read_to_string(&args[1])?;
    let rows: Vec<_> = data.lines().collect();
    let (warm, _, _) = window(&plan, &rows, Duration::from_millis(args[2].parse()?))?;
    let (n, ns, check) = window(&plan, &rows, Duration::from_millis(args[3].parse()?))?;
    let samples: usize = args[4].parse()?;
    let mut times = Vec::with_capacity(samples);
    let mut guard = 0;
    for i in 0..samples {
        let input = rows[i % rows.len()];
        let start = Instant::now();
        let out = apply(&plan, input)?;
        times.push(start.elapsed().as_nanos());
        guard += out.len() + out.as_bytes()[out.len() / 2] as usize;
    }
    std::hint::black_box(guard);
    println!(r#"{{"n":{n},"ns":{ns},"check":{check},"warm":{warm},"times":{times:?}}}"#);
    Ok(())
}
#[test]
fn nested() {
    let plan = compile_plan(include_str!("../../examples/order/plan.json")).unwrap();
    let sample = include_str!("../../examples/order/input.jsonl")
        .lines()
        .next()
        .unwrap();
    assert_eq!(
        apply(&plan, sample).unwrap(),
        include_str!("../../examples/order/output.jsonl")
            .lines()
            .next()
            .unwrap()
    );
    assert!(apply(&plan, "{}").is_err());
    assert!(apply(&plan, "{").is_err());
}
