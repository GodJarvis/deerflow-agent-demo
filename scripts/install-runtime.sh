#!/bin/sh
# 从发布包安装官方 Python workspace，使用上游 uv.lock 固定传递依赖。
set -eu
project_dir=$(cd "$(dirname "$0")/.." && pwd)
build_dir=$(mktemp -d)
trap 'rm -rf "$build_dir"' EXIT
version=2.2.0
archive="$build_dir/deer-flow.tar.gz"
curl --fail --silent --show-error --location --retry 3 \
    "https://codeload.github.com/bytedance/deer-flow/tar.gz/refs/tags/v$version" -o "$archive"
echo "173dbdd3ec3747187c47ee8e53f83de48379e6551a8adf430443bdc1f92075f5  $archive" | sha256sum -c -
tar -xzf "$archive" -C "$build_dir" "deer-flow-$version/backend" "deer-flow-$version/LICENSE"
UV_PROJECT_ENVIRONMENT="$project_dir/.venv" uv sync \
    --project "$build_dir/deer-flow-$version/backend" --python 3.12 \
    --frozen --no-dev --no-install-project --no-editable
install -Dm644 "$build_dir/deer-flow-$version/LICENSE" "$project_dir/.venv/share/licenses/deer-flow/LICENSE"
