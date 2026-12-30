// The C transport copies each slice during the call. Only this application thread accesses it.
use super::{Res, Step, apply};
use std::fs;

#[link(name = "mibus")]
unsafe extern "C" {
    fn mi_open(topic: *const u8, size: usize, port: u32) -> i32;
    fn mi_receive(data: *mut u8, capacity: usize) -> i32;
    fn mi_publish(data: *const u8, size: usize) -> i32;
    fn mi_finish() -> i32;
}

pub(super) fn run(plan: &[Step], args: &[String]) -> Res<()> {
    if !matches!(args.len(), 3 | 4) {
        return Err("expected TOPIC PORT N [PRIME]".into());
    }
    let topic = &args[0];
    let port = args[1].parse::<u32>()?;
    let count = args[2].parse::<usize>()?;
    if let Some(path) = args.get(3) {
        let data = fs::read_to_string(path)?;
        let rows: Vec<&str> = data.lines().collect();
        for i in 0..4096 {
            if apply(plan, rows[i % rows.len()])?.is_empty() {
                return Err("empty output".into());
            }
        }
    }
    let mut buffer = vec![0u8; 131072];
    if unsafe { mi_open(topic.as_ptr(), topic.len(), port) } != 0 {
        return Err("session failed".into());
    }
    for _ in 0..count {
        let n = unsafe { mi_receive(buffer.as_mut_ptr(), buffer.len()) };
        if n <= 0 || n as usize >= buffer.len() {
            return Err("bad envelope length".into());
        }
        let event = apply(plan, std::str::from_utf8(&buffer[..n as usize])?)?;
        if unsafe { mi_publish(event.as_ptr(), event.len()) } != 0 {
            return Err("publish failed".into());
        }
    }
    if unsafe { mi_finish() } != 0 {
        return Err("confirmations failed".into());
    }
    Ok(())
}
