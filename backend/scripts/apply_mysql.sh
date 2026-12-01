#!/bin/bash
set -euo pipefail
trap 'rm -f /tmp/joethuku-client.cnf /tmp/joethuku-provision.sql' EXIT
python3 - << 'PY'
import configparser
from pathlib import Path
parser = configparser.ConfigParser()
parser.read("/etc/mysql/debian.cnf")
user = parser.get("client", "user")
password = parser.get("client", "password")
Path("/tmp/joethuku-client.cnf").write_text(
    f"[client]\nuser={user}\npassword={password}\nhost=localhost\nprotocol=socket\n"
)
PY
chmod 600 /tmp/joethuku-client.cnf
/usr/bin/mysql --defaults-extra-file=/tmp/joethuku-client.cnf < /tmp/joethuku-provision.sql
rm -f /tmp/joethuku-client.cnf /tmp/joethuku-provision.sql
echo PROVISION_OK
