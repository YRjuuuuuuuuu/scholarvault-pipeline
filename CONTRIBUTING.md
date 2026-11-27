# Contributing

Use the synthetic demo for bug reports. Include the command, observed JSON state, expected state, and steps to reproduce it in a temporary vault. Redact library metadata, local paths, and attachment names.

~~~text
python -m pip install .
python -m unittest discover -s tests -v
~~~

Cover recovery, invalid inputs, and whether existing files survive a failure. Document any changes to CLI exit codes, storage conventions, or required fields in docs/workflow.md.
