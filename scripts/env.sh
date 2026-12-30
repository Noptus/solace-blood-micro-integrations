# Source from the project root.
ROOT="$PWD"
export JAVA_HOME="${JAVA_HOME:-/opt/homebrew/opt/openjdk}"
export CARGO_HOME="$ROOT/work/tools/cargo" RUSTUP_HOME="$ROOT/work/tools/rustup"
export PATH="$ROOT/work/tools/blood:$CARGO_HOME/bin:$JAVA_HOME/bin:$PATH"
export TMPDIR="$ROOT/work/tmp"
export CLASSPATH="$ROOT/work/classes:$ROOT/work/processor/app/classes:$ROOT/work/processor/app/resources:$ROOT/work/processor/app/libs/*"
export RUSTFLAGS="-C target-cpu=native"
export CARGO_TARGET_DIR="$ROOT/work/target"
