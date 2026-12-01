#!/bin/bash
# Cloudera AI runs this when building a model image (Models > Build); sessions/jobs/apps do not use it.
pip3 install -r model/requirements.txt -c constraints-cloudera.txt
