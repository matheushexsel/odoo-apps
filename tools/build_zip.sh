#!/usr/bin/env bash
# Gera dist/<modulo>-<versao>.zip no formato que a App Store aceita (pasta do módulo na raiz do zip).
set -euo pipefail
cd "$(dirname "$0")/.."
mod="${1:?uso: tools/build_zip.sh <nome_do_modulo>}"
[ -f "$mod/__manifest__.py" ] || { echo "módulo $mod não encontrado"; exit 1; }
ver=$(python3 -c "import ast,sys; print(ast.literal_eval(open('$mod/__manifest__.py').read())['version'])")
mkdir -p dist
rm -f "dist/$mod-$ver.zip"
zip -qr "dist/$mod-$ver.zip" "$mod" -x '*/__pycache__/*' '*.pyc' '*/.gitkeep'
echo "dist/$mod-$ver.zip"
