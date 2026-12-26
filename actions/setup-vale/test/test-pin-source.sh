#!/usr/bin/env bash
# Which pin does setup-vale.sh read, and when does it refuse instead (#631)?
#
# Precedence, first match wins: the `version` + `sha256` inputs, the caller's
# version file, then the .vale-version that ships with the action. The last
# one is read only when the caller pins nothing at all. A source that is
# present but wrong must be refused -- it must never fall through to the next.
#
# Runs offline, from any directory: `bash actions/setup-vale/test/test-pin-source.sh`.
# The script under test is copied into a scratch tree shaped like a checkout
# of this repository (<root>/actions/setup-vale/setup-vale.sh next to
# <root>/.vale-version), so the test owns the shipped file. `curl` and `uname`
# are stubs first on PATH; the script resolves both through PATH, so it needs
# no test-only switch. Every release asset is a tarball built here whose
# `vale` prints its version, with a real SHA-256 that the script verifies.
set -euo pipefail

here="$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
readonly SCRIPT="${here}/../setup-vale.sh"

# Three versions, one per source, so the installed version names the source.
readonly V_ACTION=3.1.1 V_CALLER=3.2.2 V_INPUTS=3.3.3

scratch="$(mktemp -d "${TMPDIR:-/tmp}/setup-vale-pin-source.XXXXXXXX")"
trap 'rm -rf "$scratch"' EXIT

stubs="${scratch}/stubs"
assets="${scratch}/assets"
mkdir "$stubs" "$assets"

cat > "${stubs}/curl" <<'STUB'
#!/usr/bin/env bash
# Records the call, then serves the asset the URL names from STUB_ASSETS.
printf '%s\n' "$*" >> "$STUB_CURL_LOG"
out="" url=""
while [[ $# -gt 0 ]]; do
  if [[ "$1" == "-o" ]]; then out="$2"; shift; fi
  url="$1"
  shift
done
cp "${STUB_ASSETS}/${url##*/}" "$out"
STUB
cat > "${stubs}/uname" <<'STUB'
#!/usr/bin/env bash
case "${1:-}" in -m) echo x86_64 ;; *) echo Linux ;; esac
STUB
chmod 0755 "${stubs}/curl" "${stubs}/uname"

# build_asset VERSION: writes the tarball and prints its SHA-256.
build_asset() {
  local version="$1" dir="${scratch}/build-$1"
  mkdir "$dir"
  printf '#!/bin/sh\necho "vale version %s"\n' "$version" > "${dir}/vale"
  chmod 0755 "${dir}/vale"
  tar -czf "${assets}/vale_${version}_Linux_64-bit.tar.gz" -C "$dir" vale
  sha256sum "${assets}/vale_${version}_Linux_64-bit.tar.gz" | cut -d' ' -f1
}
SHA_ACTION="$(build_asset "$V_ACTION")"
SHA_CALLER="$(build_asset "$V_CALLER")"
SHA_INPUTS="$(build_asset "$V_INPUTS")"
readonly SHA_ACTION SHA_CALLER SHA_INPUTS

# pin VERSION SHA [ASSET_VERSION]: the text of a version file.
pin() {
  printf '# a comment\nVALE_VERSION=%s\nVALE_SHA256=%s  vale_%s_Linux_64-bit.tar.gz\n' "$1" "$2" "${3:-$1}"
}

failures=0
case_no=0
case_dir="" checkout="" workspace="" action_script=""

# new_case NAME: a fresh checkout that ships a valid pin, and an empty caller
# workspace next to it.
new_case() {
  case_no=$((case_no + 1))
  case_name="$1"
  case_dir="${scratch}/case-${case_no}"
  checkout="${case_dir}/checkout"
  workspace="${case_dir}/workspace"
  mkdir -p "${checkout}/actions/setup-vale" "$workspace" "${case_dir}/runner-temp"
  cp "$SCRIPT" "${checkout}/actions/setup-vale/setup-vale.sh"
  action_script="${checkout}/actions/setup-vale/setup-vale.sh"
  pin "$V_ACTION" "$SHA_ACTION" > "${checkout}/.vale-version"
  : > "${case_dir}/output"
  : > "${case_dir}/path"
  : > "${case_dir}/curl.log"
}

# run_action [NAME=VALUE ...]: runs the script from the caller's workspace with
# the given INPUT_* variables and nothing else of this shell's environment
# that it reads.
run_action() {
  code=0
  (
    cd "$workspace"
    env -u INPUT_VERSION -u INPUT_SHA256 -u INPUT_VERSION_FILE \
      PATH="${stubs}:${PATH}" \
      RUNNER_TEMP="${case_dir}/runner-temp" \
      GITHUB_OUTPUT="${case_dir}/output" \
      GITHUB_PATH="${case_dir}/path" \
      STUB_CURL_LOG="${case_dir}/curl.log" \
      STUB_ASSETS="$assets" \
      "$@" bash "$action_script"
  ) > "${case_dir}/log" 2>&1 || code=$?
}

output() { sed -n "s/^$1=//p" "${case_dir}/output"; }

fail() {
  failures=$((failures + 1))
  echo "FAIL [${case_name}] $1"
  sed 's/^/    | /' "${case_dir}/log"
}

# expect_installed SOURCE VERSION
expect_installed() {
  local source="$1" version="$2" dir printed
  [[ "$code" -eq 0 ]] || { fail "exit code ${code}, expected 0"; return; }
  [[ "$(output result)" == "installed" ]] || { fail "result is '$(output result)', expected 'installed'"; return; }
  [[ "$(output pin-source)" == "$source" ]] || { fail "pin-source is '$(output pin-source)', expected '${source}'"; return; }
  [[ "$(output vale-version)" == "$version" ]] || { fail "vale-version is '$(output vale-version)', expected '${version}'"; return; }
  grep -q "pin-source=${source}" "${case_dir}/log" || { fail "the log does not name the source '${source}'"; return; }
  # The fallback announces itself; the caller's own pins never do.
  if [[ "$source" == "action-file" ]]; then
    grep -q '^::notice title=setup-vale::' "${case_dir}/log" || { fail "the fallback was not announced with a notice"; return; }
  elif grep -q '^::notice' "${case_dir}/log"; then
    fail "a notice was printed for the source '${source}'"; return
  fi
  dir="$(cat "${case_dir}/path")"
  printed="$("${dir}/vale" --version)"
  [[ "$printed" == "vale version ${version}" ]] || { fail "the vale on PATH prints '${printed}'"; return; }
  [[ "$(wc -l < "${case_dir}/curl.log")" -eq 1 ]] || { fail "expected exactly one download"; return; }
  grep -q "/v${version}/vale_${version}_Linux_64-bit.tar.gz" "${case_dir}/curl.log" || { fail "downloaded another asset than ${version}"; return; }
  echo "ok   [${case_name}] installed ${version} from ${source}"
}

# expect_refused RESULT SOURCE DOWNLOADS [MESSAGE]: SOURCE is the expected
# pin-source output, empty when the script must refuse before it reads any
# source. MESSAGE is a fragment the error annotation must carry, for refusals
# that the outputs alone can't tell apart.
expect_refused() {
  local result="$1" source="$2" downloads="$3" message="${4:-}"
  grep -q "^::error title=setup-vale (${result})::.*${message}" "${case_dir}/log" || { fail "no '${result}' annotation carrying '${message}'"; return; }
  [[ "$code" -ne 0 ]] || { fail "exit code 0, expected a refusal"; return; }
  [[ "$(output result)" == "$result" ]] || { fail "result is '$(output result)', expected '${result}'"; return; }
  [[ "$(output pin-source)" == "$source" ]] || { fail "pin-source is '$(output pin-source)', expected '${source}'"; return; }
  [[ -z "$(output vale-version)" ]] || { fail "vale-version is set on a refusal"; return; }
  [[ ! -s "${case_dir}/path" ]] || { fail "a directory reached GITHUB_PATH"; return; }
  [[ -z "$(find "${case_dir}/runner-temp" -name vale -print -quit)" ]] || { fail "a vale was left under RUNNER_TEMP"; return; }
  [[ "$(wc -l < "${case_dir}/curl.log")" -eq "$downloads" ]] || { fail "expected ${downloads} download(s), saw $(wc -l < "${case_dir}/curl.log")"; return; }
  echo "ok   [${case_name}] refused with ${result}"
}

# --- the fallback -----------------------------------------------------------

new_case "no inputs, no caller file: the action's own file"
run_action
expect_installed action-file "$V_ACTION"

new_case "version-file set to its default explicitly, no caller file: the action's own file"
run_action INPUT_VERSION_FILE=.vale-version
expect_installed action-file "$V_ACTION"

new_case "version-file set to the empty string, no caller file: the action's own file"
run_action INPUT_VERSION_FILE=
expect_installed action-file "$V_ACTION"

# --- precedence -------------------------------------------------------------

new_case "caller file beats the action's own file"
pin "$V_CALLER" "$SHA_CALLER" > "${workspace}/.vale-version"
run_action
expect_installed caller-file "$V_CALLER"

new_case "a caller file at another path beats the action's own file"
pin "$V_CALLER" "$SHA_CALLER" > "${workspace}/pin.txt"
run_action INPUT_VERSION_FILE=pin.txt
expect_installed caller-file "$V_CALLER"

new_case "inputs beat the caller file and the action's own file"
pin "$V_CALLER" "$SHA_CALLER" > "${workspace}/.vale-version"
run_action INPUT_VERSION="$V_INPUTS" INPUT_SHA256="$SHA_INPUTS"
expect_installed inputs "$V_INPUTS"

new_case "inputs beat the action's own file when the caller has no file"
run_action INPUT_VERSION="$V_INPUTS" INPUT_SHA256="$SHA_INPUTS"
expect_installed inputs "$V_INPUTS"

# --- a wrong source is refused, it never falls through ------------------------

new_case "only 'version' set: refused, not the action's own file"
run_action INPUT_VERSION="$V_INPUTS"
expect_refused invalid-pin inputs 0

new_case "only 'sha256' set: refused, not the action's own file"
run_action INPUT_SHA256="$SHA_INPUTS"
expect_refused invalid-pin inputs 0

new_case "malformed caller file: refused, not the action's own file"
printf 'VALE_VERSION=%s\n' "$V_CALLER" > "${workspace}/.vale-version"
run_action
expect_refused invalid-pin caller-file 0

new_case "empty caller file: refused, not the action's own file"
: > "${workspace}/.vale-version"
run_action
expect_refused invalid-pin caller-file 0

new_case "caller file whose checksum line names another version: refused"
pin "$V_CALLER" "$SHA_ACTION" "$V_ACTION" > "${workspace}/.vale-version"
run_action
expect_refused invalid-pin caller-file 0

new_case "a version file the caller named is missing: refused, not the action's own file"
run_action INPUT_VERSION_FILE=config/.vale-version
expect_refused invalid-pin "" 0 "Version file 'config/.vale-version' does not exist"

new_case "the default path spelled another way is a named file: refused when missing"
run_action INPUT_VERSION_FILE=./.vale-version
expect_refused invalid-pin "" 0 "Version file './.vale-version' does not exist"

new_case "a dangling symlink at the default path: refused, not the action's own file"
ln -s does-not-exist "${workspace}/.vale-version"
run_action
expect_refused invalid-pin "" 0 "is not a regular file"

new_case "a directory at the default path: refused, not the action's own file"
mkdir "${workspace}/.vale-version"
run_action
expect_refused invalid-pin "" 0 "is not a regular file"

# --- the action's own file is verified like any other -------------------------

new_case "the action's own file with a wrong checksum: mismatch, nothing unpacked"
pin "$V_ACTION" "$SHA_CALLER" > "${checkout}/.vale-version"
run_action
expect_refused checksum-mismatch action-file 1

new_case "the action's own file with a checksum line for another version: refused"
pin "$V_CALLER" "$SHA_ACTION" "$V_ACTION" > "${checkout}/.vale-version"
run_action
expect_refused invalid-pin action-file 0

new_case "the action's own file malformed: refused"
printf 'VALE_VERSION=%s\n' "$V_ACTION" > "${checkout}/.vale-version"
run_action
expect_refused invalid-pin action-file 0

# --- only a file inside the action's own checkout counts ----------------------

new_case "the checkout ships no file: refused"
rm "${checkout}/.vale-version"
run_action
expect_refused invalid-pin "" 0 "this copy of the action ships none"

new_case "the action's own file is a symlink: refused"
pin "$V_ACTION" "$SHA_ACTION" > "${case_dir}/elsewhere"
rm "${checkout}/.vale-version"
ln -s "${case_dir}/elsewhere" "${checkout}/.vale-version"
run_action
expect_refused invalid-pin "" 0 "this copy of the action ships none"

new_case "a copy of the script outside actions/setup-vale has no file of its own: refused"
mkdir -p "${checkout}/vendored/setup-vale"
cp "$SCRIPT" "${checkout}/vendored/setup-vale/setup-vale.sh"
# Valid pins two levels up and beside the copy: neither is the action's own.
pin "$V_ACTION" "$SHA_ACTION" > "${checkout}/vendored/setup-vale/.vale-version"
action_script="${checkout}/vendored/setup-vale/setup-vale.sh"
run_action
expect_refused invalid-pin "" 0 "this copy of the action ships none"

new_case "the script reached through a symlinked directory still finds its own checkout"
ln -s "${checkout}/actions/setup-vale" "${case_dir}/link"
action_script="${case_dir}/link/setup-vale.sh"
run_action
expect_installed action-file "$V_ACTION"

echo
if [[ "$failures" -ne 0 ]]; then
  echo "${failures} of ${case_no} cases failed."
  exit 1
fi
echo "All ${case_no} cases passed."
