// Same decision for the native harness and the optional browser experiment.
// Bit 0 = photo, 1 = upload receipt, 2 = command reply, 3 = accepted,
// 4 = matching id. Missing or inconsistent evidence keeps the submission.
#[cfg_attr(target_arch = "wasm32", unsafe(no_mangle))]
pub extern "C" fn next_step(flags: u32) -> u32 {
    match flags {
        1 => 1,       // stage
        0 | 2 => 2,   // submit
        28 | 30 => 3, // remove
        _ => 0,       // hold
    }
}
