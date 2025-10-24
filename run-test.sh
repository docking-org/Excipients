#! /bin/bash

set -m 
gunicorn --access-logfile /tmp/excipients.ucsf.bkslab.org.acc --max-requests 10 --bind :8096 excipients:app --workers 3 --timeout 1000

# fg %1
