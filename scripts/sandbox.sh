#!/usr/bin/env bash
# Run a command inside a bubblewrap sandbox, optionally under strace.
#
#   scripts/sandbox.sh [--no-net] [--trace FILE] [--env KEY=VALUE]... --dir DIR -- command...
#
# Inside the sandbox:
#   - DIR is mounted read-write at /work and is the working directory. Nothing else is writable
#     except an empty /tmp and an empty home.
#   - The home directory is an empty tmpfs (/home/sandbox): no SSH keys, no dotfiles, no secrets.
#   - The environment is empty except PATH, HOME, LANG and what --env adds.
#   - /usr, /lib*, /bin, /sbin and a few files under /etc are read-only.
#   - Node, uv and uv's Python builds are mounted read-only under /opt, when found.
#   - --no-net removes the network. Without it the network is the host's.
#   - --trace FILE records network, file and process system calls with strace, and those that
#     write to, copy, close or flag a descriptor, for scripts/gate_trace.py to read. The sandbox has
#     its own PID namespace, so strace also writes the number each new thread or process has
#     outside it (strace 5.9 or later).
#
# This is the first-run sandbox of the security gate (see the add-tool skill). Linux only.
set -euo pipefail

net=1
trace=""
dir=""
extra_env=()

while [ $# -gt 0 ]; do
  case "$1" in
    --no-net) net=0; shift ;;
    --trace) trace="$2"; shift 2 ;;
    --dir) dir="$2"; shift 2 ;;
    --env) extra_env+=("$2"); shift 2 ;;
    --) shift; break ;;
    *) echo "sandbox.sh: unknown option: $1" >&2; exit 2 ;;
  esac
done

if [ -z "$dir" ] || [ $# -eq 0 ]; then
  echo "usage: scripts/sandbox.sh [--no-net] [--trace FILE] [--env KEY=VALUE]... --dir DIR -- command..." >&2
  exit 2
fi
if ! command -v bwrap >/dev/null 2>&1; then
  echo "sandbox.sh: bubblewrap (bwrap) is not installed; the gate cannot run here" >&2
  exit 2
fi
if [ ! -d "$dir" ]; then
  echo "sandbox.sh: not a directory: $dir" >&2
  exit 2
fi
dir="$(cd "$dir" && pwd)"

args=(
  --unshare-all --die-with-parent --new-session
  --clearenv
  --setenv HOME /home/sandbox
  --setenv LANG C.UTF-8
  --ro-bind /usr /usr
  --proc /proc
  --dev /dev
  --tmpfs /tmp
  --tmpfs /home
  --dir /home/sandbox
  --bind "$dir" /work
  --chdir /work
)
path="/usr/local/bin:/usr/bin:/bin"

for link in /lib /lib32 /lib64 /libx32 /bin /sbin; do
  [ -e "$link" ] && args+=(--ro-bind "$link" "$link")
done
for file in /etc/resolv.conf /etc/hosts /etc/nsswitch.conf /etc/ssl /etc/ca-certificates \
  /etc/ld.so.cache /etc/localtime; do
  [ -e "$file" ] && args+=(--ro-bind "$file" "$file")
done

# Toolchains live under the real home; mount only them, read-only, under /opt.
node_bin=""
if command -v nodenv >/dev/null 2>&1; then
  node_bin="$(nodenv which node 2>/dev/null || true)"
fi
if [ -z "$node_bin" ] && command -v node >/dev/null 2>&1; then
  node_bin="$(readlink -f "$(command -v node)")"
fi
if [ -n "$node_bin" ] && [ -x "$node_bin" ]; then
  args+=(--ro-bind "$(dirname "$(dirname "$node_bin")")" /opt/node)
  path="/opt/node/bin:$path"
fi
if command -v uv >/dev/null 2>&1; then
  args+=(--ro-bind "$(readlink -f "$(command -v uv)")" /opt/uv/uv)
  path="/opt/uv:$path"
  python_dir="$(uv python dir 2>/dev/null || true)"
  if [ -n "$python_dir" ] && [ -d "$python_dir" ]; then
    args+=(--ro-bind "$python_dir" /opt/uv-python)
    args+=(--setenv UV_PYTHON_INSTALL_DIR /opt/uv-python --setenv UV_PYTHON_DOWNLOADS never)
  fi
  args+=(--setenv UV_CACHE_DIR /tmp/uv-cache --setenv UV_NO_CONFIG 1)
fi
args+=(--setenv PATH "$path")
args+=(--setenv npm_config_cache /tmp/npm-cache --setenv npm_config_update_notifier false)

[ "$net" -eq 1 ] && args+=(--share-net)

for pair in "${extra_env[@]}"; do
  args+=(--setenv "${pair%%=*}" "${pair#*=}")
done

if [ -n "$trace" ]; then
  if ! command -v strace >/dev/null 2>&1; then
    echo "sandbox.sh: strace is not installed; cannot record a trace" >&2
    exit 2
  fi
  # "?" lets dup2 be missing: arm64 has no such call.
  exec strace -f --pidns-translation -qq -xx -s 4096 \
    -e 'trace=%network,%file,%process,write,writev,dup,?dup2,dup3,fcntl,ioctl,close' \
    -o "$trace" \
    bwrap "${args[@]}" "$@"
fi
exec bwrap "${args[@]}" "$@"
