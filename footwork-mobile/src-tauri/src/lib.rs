/// Schedule in whole days. A missed cue returns to the immediate practice queue.
#[tauri::command]
fn review(interval: u32, correct: bool) -> u32 {
    if !correct {
        0
    } else {
        interval.saturating_mul(2).clamp(1, 14)
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![review])
        .run(tauri::generate_context!())
        .expect("Footwork runtime failed");
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn intervals() {
        assert_eq!(review(0, true), 1);
        assert_eq!(review(2, true), 4);
        assert_eq!(review(8, true), 14);
        assert_eq!(review(14, false), 0);
    }
}
