# Security and privacy

This project is a local development preview for one trusted operating-system account. Keep the server on loopback, close it after use and limit access to the data folder. Do not use a public tunnel or run multiple writers against the same session folder. No hosted release or managed customer support is available.

To disclose a problem, use the repository host's private vulnerability reporting feature when available or contact the maintainer privately. Do not put credentials, candidate information or working attack details in public issues. Include the commit, environment, affected feature, impact and minimal synthetic reproduction. Maintainers should acknowledge privately, assess affected versions, coordinate the fix and publish release notes after remediation.

For suspected disclosure, stop the server, revoke affected credentials through the provider, restrict access to the data directory and identify affected sessions. Preserve only necessary records under your applicable retention rules. Contact affected parties through an authorized channel. Verify recovery with synthetic data before reconnecting. See [local operations](docs/local-operations.md) for data flows.

The application has no built-in disk encryption, external incident monitoring or hosted tenant administration. Filtered text can still contain identifiers. Uploaded documents are parsed in-process. Do not accept files from untrusted third parties on a shared machine.
