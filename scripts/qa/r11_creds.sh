#!/bin/bash
# Runs ON the remote: set a random Administrator password + API key for the QA site, write to a 0600 file (never printed).
export FBENCH_ROOT=$HOME/rts/frappe PATH=$HOME/rts/bin:$PATH
B=$HOME/rts/frappe/benches/r11f; cd $B || exit 2
D=$HOME/rts/secrets/20261209-final4; mkdir -p $D
cat > $D/creds.py <<'PY'
import os
from frappe.utils.password import update_password
pw = frappe.generate_hash(length=20)
update_password("Administrator", pw)
u = frappe.get_doc("User", "Administrator")
if not u.api_key: u.api_key = frappe.generate_hash(length=15)
sec = frappe.generate_hash(length=15); u.api_secret = sec; u.save(ignore_permissions=True)
frappe.db.commit()
p = os.path.expanduser("~/rts/secrets/20261209-final4/creds.env")
fd = os.open(p, os.O_WRONLY|os.O_CREAT|os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f: f.write(f"PW={pw}\nKEY={u.api_key}\nSECRET={sec}\n")
print("creds written")
PY
bench --site r11f.localhost console < $D/creds.py 2>&1 | tail -3
