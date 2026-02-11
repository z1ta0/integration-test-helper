import mysql.connector
import requests
import sys
import os
import subprocess
import time
from datetime import datetime

# --- Configuration ---
import json

# --- Configuration Globals ---
DB_CONFIG = {}
MYSQL_BIN_DIR = ''
API_CONFIG = {}
TABLES = []

def load_config():
    global DB_CONFIG, API_CONFIG, TABLES, MYSQL_BIN_DIR
    try:
        config_path = os.path.join(os.path.dirname(__file__), 'config.json')
        with open(config_path, 'r') as f:
            config = json.load(f)
            DB_CONFIG = config['db']
            API_CONFIG = config['api']
            TABLES = config['tables']
            MYSQL_BIN_DIR = config.get('mysql_bin_dir', '')
    except FileNotFoundError:
        print("Error: config.json not found.")
        print("Please copy config.example.json to config.json and update with your settings.")
        sys.exit(1)
    except KeyError as e:
        print(f"Error: Missing key in config.json: {e}")
        sys.exit(1)


def get_mysql_cmd(tool_name):
    """Returns the full path to a mysql tool, or just the name if not configured."""
    if MYSQL_BIN_DIR:
        return os.path.join(MYSQL_BIN_DIR, tool_name)
    return tool_name

def get_db_connection():
    try:
        # Strip port from config for connector if it's there? mysql.connector expects 'port' as int.
        # It handles it fine.
        return mysql.connector.connect(**DB_CONFIG)
    except mysql.connector.Error as err:
        print(f"Error connecting to DB: {err}")
        sys.exit(1)

def run_shell_command(cmd, env=None):
    """Runs a shell command and checks for errors."""
    try:
        # Merge current env with passed env
        full_env = os.environ.copy()
        if env:
            full_env.update(env)
            
        subprocess.run(cmd, shell=True, check=True, env=full_env, executable='/bin/bash')
    except subprocess.CalledProcessError as e:
        print(f"Command failed: {e}")
        raise

def backup_tables_to_file(tables, filename):
    """Backs up specified tables to a SQL file using mysqldump."""
    print(f"  Dumping tables {', '.join(tables)} to `{filename}`...")
    
    mysqldump = get_mysql_cmd('mysqldump')
    
    # Construct command
    # --skip-comments to make diffs easier? Or defaults are fine.
    # --add-drop-table is default.
    tables_str = " ".join(tables)
    host = DB_CONFIG['host']
    port = DB_CONFIG.get('port', 3306)
    user = DB_CONFIG['user']
    db = DB_CONFIG['database']
    
    # We pass password via env var MYSQL_PWD to avoid warning/ps seeing it
    env = {'MYSQL_PWD': DB_CONFIG['password']}
    
    cmd = f'"{mysqldump}" --no-create-info -h {host} -P {port} -u {user} {db} {tables_str} > "{filename}"'
    
    run_shell_command(cmd, env=env)
    print("  Backup successful.")

def restore_tables_from_file(conn, tables, filename):
    """Restores DB state from a SQL file."""
    print(f"  Restoring tables from `{filename}`...")
    
    # Since dump is data-only, we must truncate tables first to avoid duplicates or mixed state
    cursor = conn.cursor()
    try:
        cursor.execute("SET FOREIGN_KEY_CHECKS=0")
        for table in tables:
            # print(f"    Truncating `{table}`...")
            cursor.execute(f"TRUNCATE TABLE `{table}`")
        cursor.execute("SET FOREIGN_KEY_CHECKS=1")
    except Exception as e:
        print(f"    Warning: Error during truncate: {e}")
    finally:
        cursor.close()
    
    mysql_tool = get_mysql_cmd('mysql')
    host = DB_CONFIG['host']
    port = DB_CONFIG.get('port', 3306)
    user = DB_CONFIG['user']
    db = DB_CONFIG['database']
    
    env = {'MYSQL_PWD': DB_CONFIG['password']}
    
    cmd = f'"{mysql_tool}" -h {host} -P {port} -u {user} {db} < "{filename}"'
    
    run_shell_command(cmd, env=env)
    print("  Restore successful.")

def create_regression_tables_in_db(conn, tables):
    """Copies current tables to [table]_regression."""
    cursor = conn.cursor()
    regression_tables = []
    print("  Creating in-DB regression tables...")
    for table in tables:
        reg_name = f"{table}_regression"
        print(f"    Copying `{table}` to `{reg_name}`...")
        try:
            cursor.execute(f"DROP TABLE IF EXISTS `{reg_name}`")
            cursor.execute(f"CREATE TABLE `{reg_name}` LIKE `{table}`")
            cursor.execute(f"INSERT INTO `{reg_name}` SELECT * FROM `{table}`")
            regression_tables.append(reg_name)
        except mysql.connector.Error as err:
            print(f"    Error creating {reg_name}: {err}")
            raise
    conn.commit()
    cursor.close()
    return regression_tables

def clean_file(filename):
    if os.path.exists(filename):
        print(f"  Removing file `{filename}`...")
        os.remove(filename)

def merge_sql_files(files, output_file):
    """Merges content of multiple SQL files into one seamless file."""
    print(f"  Merging files into `{output_file}`...")
    
    # Markers to identify standard mysqldump header/footer boundaries
    # Header ends with finding this line
    header_end_marker = "SQL_NOTES=0 */;"
    # Footer starts with finding this line
    footer_start_marker = "SET TIME_ZONE=@OLD_TIME_ZONE */;"
    
    footer_buffer = []

    try:
        with open(output_file, 'w', encoding='utf-8') as outfile:
            for index, filename in enumerate(files):
                if not os.path.exists(filename):
                    continue
                
                with open(filename, 'r', encoding='utf-8') as infile:
                    header_passed = False
                    
                    # For the first file, we consider the header "passed" immediately 
                    # because we WANT to write it.
                    if index == 0:
                        header_passed = True
                    
                    for line in infile:
                        # Check for Footer start
                        if footer_start_marker in line:
                            # We found the footer of this file.
                            # We stop writing content from this file.
                            # We save this footer to write it ONLY at the very end of the combined file.
                            # (Overwriting previous footer_buffer is fine, they should be identical)
                            footer_buffer = [line] + infile.readlines()
                            break
                        
                        # Check key logic
                        if header_passed:
                            outfile.write(line)
                        else:
                            # We are in the header of a subsequent file (index > 0).
                            # We want to skip until we hit the end of the header.
                            if header_end_marker in line:
                                header_passed = True
                                # Don't write the marker line itself for subsequent files? 
                                # Actually, usually it's better to verify if we need it. 
                                # But standard dump has one header block. 
                                # So skipping it is correct.
    
        # Append the footer once at the end
        with open(output_file, 'a', encoding='utf-8') as outfile:
            outfile.writelines(footer_buffer)
            
        print("  Merge successful.")
    except Exception as e:
        print(f"  Error merging files: {e}")

def substitute_variables_recursive(data, variables):
    """Recursively substitutes variables in data (dict, list, or str)."""
    if not variables:
        return data
        
    if isinstance(data, str):
        try:
            return data.format(**variables)
        except (IndexError, ValueError, KeyError):
            return data
    elif isinstance(data, list):
        return [substitute_variables_recursive(item, variables) for item in data]
    elif isinstance(data, dict):
        return {k: substitute_variables_recursive(v, variables) for k, v in data.items()}
    else:
        return data

def call_api():
    print("--- Step 2: Calling API ---")
    
    # 1. Prepare Variables
    path_vars = API_CONFIG.get('path_variables', {})

    # 2. Format URL
    url = API_CONFIG['url_template']
    if path_vars:
        url = url.format(**path_vars)
    
    # 3. Method
    method = API_CONFIG['method'].upper()
    
    print(f"  {method} {url}")
    if API_CONFIG.get('query_params'):
        print(f"  Params: {API_CONFIG['query_params']}")

    # 4. Prepare Body (Handle List or Dict and Variable Substitution)
    body = API_CONFIG.get('body')
    if body:
        body = substitute_variables_recursive(body, path_vars)
        print(f"  Body: {body}")
        
    try:
        response = requests.request(
            method=method,
            url=url,
            params=API_CONFIG.get('query_params'),
            json=body,
            headers=API_CONFIG.get('headers')
        )
        
        print(f"  Response Status: {response.status_code}")
        print(f"  Response Body: {response.text}")

        
    except Exception as e:
        print(f"  API Call Failed: {e}")
        res = input("  API call failed. Continue? (y/n) ")
        if res.lower() != 'y':
            sys.exit(1)
    print("API step finished.\n")

def run_review_step():
    print("--- Step 3: Review ---")
    print("The API has been called. Please check the database content.")
    
    while True:
        choice = input("Do you Approve (y) or Reject (n) changes? ")
        if choice.lower() in ['y', 'yes']:
            return True
        elif choice.lower() in ['n', 'no']:
            return False

def main():
    print("Starting Integration Test Helper...")
    load_config()
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    pre_api_dump_file = f"pre_api_{timestamp}.sql"
    
    conn = get_db_connection()
    
    try:
        # Step 1: Backup
        print("--- Step 1: Backing up (Dump to File) ---")
        backup_tables_to_file(TABLES, pre_api_dump_file)
        print()
        
        # Step 2: API
        call_api()
        
        # Step 3: Review
        approved = run_review_step()
        
        if approved:
            print("\n--- Step 4: Approved ---")
            # 1. Create Regression Tables in DB
            reg_tables = create_regression_tables_in_db(conn, TABLES)
            
            # 2. Dump Regression Tables
            reg_dump_file = f"post_api_{timestamp}.sql"
            print(f"  Dumping regression tables to `{reg_dump_file}`...")
            backup_tables_to_file(reg_tables, reg_dump_file)
            
            # 3. Merge files
            combined_file = "billing_regression_data.sql"
            merge_sql_files([pre_api_dump_file, reg_dump_file], combined_file)

            # 4. Cleanup intermediate files
            clean_file(pre_api_dump_file)
            clean_file(reg_dump_file)

            # 5. Done
            print(f"  Done. \n  - Regression backup: {combined_file}")
            
        else:
            print("\n--- Step 4: Rejected (Rollback) ---")
            # 1. Restore from Pre-API dump
            restore_tables_from_file(conn, TABLES, pre_api_dump_file)
            
            # 2. Cleanup
            print("  Cleaning up backup file...")
            clean_file(pre_api_dump_file)
            print("  Rollback complete.")
            
    finally:
        if conn and conn.is_connected():
            conn.close()

if __name__ == "__main__":
    main()
