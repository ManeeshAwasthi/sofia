#!/bin/sh
cd "$(dirname "$0")" || exit 1
python3 -m sofia serve
printf 'Press Enter to close.'
read -r _
