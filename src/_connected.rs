//! Celvet's connected functions for Rust.

/// Rust has no JSON values for celFromJson yet: its JSON crates aren't in std.
pub(crate) fn json_values_missing_in() -> std::sync::Arc<String> {
    std::sync::Arc::new("Rust".to_string())
}
