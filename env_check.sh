#!/usr/bin/env bash
cd "$(dirname "$0")" || exit 1

MIN_DISK_GB=20
PY=.venv/bin/python
[ -x "$PY" ] || PY=python3
fail=0

ok()  { printf '  ok    %s\n' "$1"; }
err() { printf '  HATA  %s\n' "$1"; fail=1; }

git_version=$(git --version 2>/dev/null | awk '{print $3}')
IFS=. read -r major minor _ <<< "${git_version:-0.0}"
if [ "$major" -gt 2 ] || { [ "$major" -eq 2 ] && [ "$minor" -ge 41 ]; }; then
  ok "git $git_version"
else
  err "git >= 2.41 gerekli, bulunan: ${git_version:-yok} (brew install git)"
fi

if ! command -v gh >/dev/null; then
  err "gh bulunamadı (brew install gh)"
elif gh auth status --hostname github.com >/dev/null 2>&1; then
  ok "gh oturumu açık"
else
  err "gh oturumu kapalı (gh auth login)"
fi

py_version=$("$PY" -c 'import platform; print(platform.python_version())' 2>/dev/null)
if "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
  ok "Python $py_version ($PY)"
else
  err "Python 3.12+ gerekli, bulunan: ${py_version:-yok} (brew install python@3.12)"
fi

for pkg in matplotlib numpy pandas scipy sklearn statsmodels; do
  if "$PY" -c "import $pkg" 2>/dev/null; then ok "$pkg"; else err "$pkg eksik (make setup)"; fi
done

free_gb=$(df -Pk . | awk 'NR==2 {print int($4 / 1048576)}')
if [ "$free_gb" -ge "$MIN_DISK_GB" ]; then
  ok "boş disk ${free_gb} GB"
else
  err "en az ${MIN_DISK_GB} GB boş disk gerekli, bulunan: ${free_gb} GB"
fi

exit $fail
