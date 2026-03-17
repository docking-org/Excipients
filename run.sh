#! /bin/bash

set -m 
gunicorn --access-logfile /tmp/excipients.ucsf.bkslab.org.acc --max-requests 100 --max-requests-jitter 10 --bind :8093 excipients:app --workers 3 --timeout 1000

fg %1
