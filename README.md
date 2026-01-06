# Integration Test Helper

A utility for managing database states during local integration testing. It automates the process of backing up data, triggering API calls, and handling regression datasets based on user approval.

## Workflow

1.  **Backup**: Snapshot configured tables to a local file.
2.  **Execution**: Trigger the defined API endpoint.
3.  **Review**: Pause for manual verification of database changes.
4.  **Decision**:
    *   **Approve**: Persists the new state as a regression dataset (`billing_regression_data.sql`).
    *   **Reject**: Rolls back the database to the pre-execution state.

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
