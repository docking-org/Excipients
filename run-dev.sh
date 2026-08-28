#! /bin/bash

set -m 
gunicorn --max-requests 100 --max-requests-jitter 20 --bind :8096 excipients:app --workers 3 --timeout 1000 --reload

fg %1
 