#!/usr/bin/env bash
# Produce a real-compile fixture: the debug container XML, its compiler log and
# debug:router, for the micro app under app/ on one Symfony minor version.
# Usage: generate.sh <symfony-minor> <output-dir-name>   (e.g. generate.sh 8.1 symfony81)
# Needs Docker and the composer:2 image; nothing is installed on the host.
set -euo pipefail

minor="$1"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
out="$here/$2"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

cp -R "$here/app/." "$work/"
if [[ "$(printf '%s\n' "8.1" "$minor" | sort -V | head -1)" == "8.1" ]]; then
  cp -R "$here/app-8.1-overlay/." "$work/"
fi
sed "s/__SYMFONY__/$minor/g" "$work/composer.json.tpl" > "$work/composer.json"
rm "$work/composer.json.tpl"

docker run --rm -v "$work:/app" -w /app composer:2 sh -c '
  composer install --no-interaction --no-progress -q &&
  APP_ENV=dev php bin/console cache:warmup -q &&
  php bin/console debug:router --format=json > router.json &&
  composer show symfony/dependency-injection | sed -n "s/^versions : \* //p" > versions.txt'

mkdir -p "$out"
cp "$work/var/cache/dev/App_KernelDevDebugContainer.xml" "$out/container.xml"
cp "$work/var/cache/dev/App_KernelDevDebugContainerCompiler.log" "$out/compiler.log"
cp "$work/router.json" "$work/versions.txt" "$out/"
echo "$out: symfony/dependency-injection $(cat "$out/versions.txt")"
