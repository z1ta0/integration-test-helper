# Integration Test Helper

A specialized utility for managing database states during specific local integration testing scenarios. It automates the process of backing up data, triggering API calls, and generating a single regression dataset based on user approval.

> **Note**: This tool is designed for limited use cases where capturing a "before & after" state of the database is required to create regression test data.

## Workflow

1.  **Backup**: Snapshots configured tables temporarily.
2.  **Execution**: Triggers the defined API endpoint.
3.  **Review**: Pauses for manual verification of database changes.
4.  **Decision**:
    *   **Approve**: Merges the "before" and "after" states into a single regression dataset (`billing_regression_data.sql`) and cleans up temporary files.
    *   **Reject**: Rolls back the database to the pre-execution state and cleans up.

## Setup

1.  **Environment**:
    ```bash
    python3 -m venv venv
    source venv/bin/activate
    pip install -r requirements.txt
    ```

2.  **Configuration**:
    Create a `config.json` file based on `config.example.json`.
    *   **Database**: Connection credentials.
    *   **Binaries**: Path to MySQL tools (leave empty if in system PATH).
    *   **API**: Target endpoint configuration.
    *   **Tables**: List of tables to track.

## Usage

```bash
source venv/bin/activate
python integration_test_helper.py
```
