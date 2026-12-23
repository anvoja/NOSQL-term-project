#!/usr/bin/env bash
set -euo pipefail

key_dir=/run/mongo-key
key_file="$key_dir/keyfile"
owner="$(id -u mongodb):$(id -g mongodb)"
key_length=1008

verify_key() {
    [[ -f "$key_file" && ! -L "$key_file" ]] &&
        [[ "$(stat -c '%u:%g:%a' "$key_file")" == "$owner:400" ]] &&
        [[ "$(wc -c < "$key_file")" -eq "$key_length" ]] &&
        LC_ALL=C grep -Eq '^[A-Za-z0-9+/]{1008}$' "$key_file"
}

if [[ -e "$key_file" || -L "$key_file" ]]; then
    if ! verify_key; then
        printf '%s\n' 'Existing keyfile has an invalid owner, mode or format.' >&2
        exit 1
    fi
    printf '%s\n' 'Verified existing keyfile.'
    exit 0
fi

for directory in /state/*; do
    if [[ -n "$(find "$directory" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
        printf '%s\n' 'Database state exists but the keyfile is missing. Restore the original keyfile.' >&2
        exit 1
    fi
done

umask 077
chown "$owner" "$key_dir"
chmod 0700 "$key_dir"
temporary_file=$(mktemp "$key_dir/.keyfile.XXXXXX")
trap 'rm -f -- "$temporary_file"' EXIT

# 756 bytes from the Linux CSPRNG encode as 1008 Base64 characters.
head -c 756 /dev/urandom | base64 -w 0 > "$temporary_file"
[[ "$(wc -c < "$temporary_file")" -eq "$key_length" ]]
chown "$owner" "$temporary_file"
chmod 0400 "$temporary_file"
# Publish only the complete file, without overwriting an existing key.
ln -- "$temporary_file" "$key_file"
verify_key
printf '%s\n' 'Generated and verified keyfile.'
