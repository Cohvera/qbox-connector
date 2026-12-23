"""Read Plenion PROJ through the official HFSQL C/S driver. No writes or uploads."""
import argparse
import ctypes as C
import json
import os
import re
from pathlib import Path
import subprocess
import socket
import sys
import tempfile
from datetime import datetime, timezone
from collections import Counter

DRIVER = '/driver/wd310hfo64.so'
SQL_DRIVER_VER = 7
SQL_DBMS_VER = 18
FIELDS = ('source_id', 'number', 'customer_id', 'name', 'description', 'created_at')
QUERY = 'SELECT IDProj,projnr,KLCLEUNIK,Naam,oms,CDATUM FROM PROJ ORDER BY IDProj'

PORTAL_FIELDS = ('source_id', 'number', 'name', 'description', 'status_id', 'status_code', 'status_label', 'revision_closed', 'out_of_wip', 'parent_source_id', 'is_project_map', 'document_type', 'version_number', 'created_date', 'document_date', 'planned_date', 'deadline', 'delivery_date', 'status_date', 'out_of_wip_date', 'sold_date', 'invoice_number', 'invoice_date', 'invoice_end_date')
PORTAL_QUERY = ("SELECT P.IDProj,P.projnr,P.Naam,P.oms,P.STAT,W.CODE,W.OMSCHR1,P.VersieAf,P.UITWIP,P.IDProjectMap,P.ProjectMap,P.BSRTCD,P.VersieNr,P.DatCre,P.CDATUM,P.DatumPlanning,P.Deadline,P.Oplevering,P.StatDat,P.DATUMUITWIP,P.DatumVerkocht,P.FAK_FakNr,P.FAK_CDatum,P.FAK_AfDatum "
               "FROM PROJ P LEFT JOIN WERK W ON P.STAT=W.WECLEUNIK AND W.TYPE='PRS' "
               "LEFT JOIN PROJ M ON P.IDProjectMap=M.IDProj "
               # Keep all current project folders and their documents, including invoiced/closed records.
               # Child status/revision flags do not filter out dossier history.
               "WHERE ((P.IDProjectMap=0 OR P.IDProjectMap IS NULL) "
               "AND P.ProjectMap=1 AND P.VersieAf=0) "
               "OR (P.IDProjectMap<>0 AND M.ProjectMap=1 "
               "AND (M.IDProjectMap=0 OR M.IDProjectMap IS NULL) "
               "AND M.VersieAf=0) "
               "ORDER BY P.IDProj")
# Optional columns are curated, simple PROJ identifiers, never remote SQL.
EXTRA_COLUMNS = {entry['source'] for entry in json.loads((Path(__file__).parent / 'hfsql-columns.json').read_text())}

def project_filter(value):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError('Ongeldige projectselectie.')
    codes, wip = value.get('statusCodes'), value.get('outOfWip')
    if (not isinstance(codes, list) or len(codes) > 100 or
            any(not isinstance(c, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,30}', c) for c in codes) or
            len(set(codes)) != len(codes) or wip not in ('any', 'on', 'off')):
        raise ValueError('Ongeldige status- of Uit WIP-filter.')
    ids = value.get('statusIds', [])
    if (not isinstance(ids, list) or len(ids) > 100 or
            any(not isinstance(i, str) or not re.fullmatch(r'[1-9][0-9]{0,19}', i) for i in ids) or
            len(set(ids)) != len(ids) or (ids and codes)):
        raise ValueError('Ongeldige status-ID-filter.')
    relationship = value.get('relationshipType', 'any')
    if relationship not in ('any', 'prospect', 'customer'):
        raise ValueError('Ongeldige prospect- of klantfilter.')
    result = {'statusCodes': sorted(codes), 'outOfWip': wip}
    if ids:
        result['statusIds'] = sorted(ids)
    if relationship != 'any':
        result['relationshipType'] = relationship
    return result if codes or ids or wip != 'any' or relationship != 'any' else None


def portal_selection(options):
    if not isinstance(options, dict):
        raise ValueError('Ongeldige kolomconfiguratie.')
    columns = options.get('selectedColumns', [])
    if (not isinstance(columns, list) or len(columns) > len(EXTRA_COLUMNS) or
            any(not isinstance(c, str) or c not in EXTRA_COLUMNS for c in columns) or len(set(columns)) != len(columns)):
        raise ValueError('Onbekende extra HFSQL-kolom; werk de reader bij.')
    columns = sorted(columns)
    select, rest = PORTAL_QUERY.split(' FROM ', 1)
    selection = project_filter(options.get('projectFilter'))
    if selection:
        if selection['statusCodes']:
            rest = rest.replace('LEFT JOIN PROJ M ON P.IDProjectMap=M.IDProj ',
                "LEFT JOIN PROJ M ON P.IDProjectMap=M.IDProj LEFT JOIN WERK WM ON M.STAT=WM.WECLEUNIK AND WM.TYPE='PRS' ")
        for alias, status_alias in (('P', 'W'), ('M', 'WM')):
            conditions = []
            if selection['statusCodes']:
                literals = ','.join("'" + code + "'" for code in selection['statusCodes'])
                conditions.append(status_alias + '.CODE IN (' + literals + ')')
            if selection.get('statusIds'):
                conditions.append(alias + '.STAT IN (' + ','.join(selection['statusIds']) + ')')
            if selection['outOfWip'] != 'any':
                conditions.append(alias + '.UITWIP=' + ('1' if selection['outOfWip'] == 'on' else '0'))
            if selection.get('relationshipType'):
                column = 'IDProsPect' if selection['relationshipType'] == 'prospect' else 'KLCLEUNIK'
                conditions.append(alias + '.' + column + '>0')
            marker = 'AND ' + alias + '.VersieAf=0)'
            rest = rest.replace(marker, 'AND ' + alias + '.VersieAf=0 AND ' + ' AND '.join(conditions) + ')')
    query = select + ''.join(',P.' + c for c in columns) + ' FROM ' + rest
    return query, PORTAL_FIELDS + tuple('extra_' + c for c in columns), columns


STATUS_FIELDS = ('status_id', 'code', 'label')
STATUSES_QUERY = "SELECT WECLEUNIK,CODE,OMSCHR1 FROM WERK WHERE TYPE='PRS' ORDER BY WECLEUNIK"

def status_query(column):
    # Accept one simple identifier, never an SQL expression or filter.
    if not isinstance(column, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,127}', column):
        raise ValueError('Geef één geldige statuskolom op; bekijk eerst ./plenion.sh columns.')
    return f'SELECT IDProj,projnr,PROJ.{column} FROM PROJ ORDER BY IDProj'


def columns_query(table):
    if not isinstance(table, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,127}', table):
        raise ValueError('Geef een eenvoudige tabelnaam op, bijvoorbeeld BSRT.')
    return f'SELECT * FROM {table} WHERE 1=0'

VEHICLE_FIELDS = ('source_id', 'plate', 'name', 'next_inspection')
VEHICLE_LIMIT = 200
RESOURCE_CODE_LIMIT = 20000
PLATE_IN_DESCRIPTION = re.compile(
    r'(?<![A-Z0-9])(?:([0-9A-Z])[ -]*([A-Z]{3})[ -]*([0-9]{3})'
    r'|([A-Z]{3})[ -]*([0-9]{3})|([0-9]{3})[ -]*([A-Z]{3}))(?![A-Z0-9])'
)


def plate_from_description(description):
    matches = {
        '-'.join(part for part in match.groups() if part)
        for match in PLATE_IN_DESCRIPTION.finditer(description.upper())
    }
    if len(matches) != 1:
        raise ValueError('De voertuigomschrijving moet één herkenbare nummerplaat bevatten.')
    return matches.pop()


def vehicle_query(selection, codes=None):
    if not isinstance(selection, dict):
        raise ValueError('Ongeldige voertuigselectie.')
    column = selection.get('filterColumn')
    value = selection.get('filterValue')
    if (column, value) == ('Rescode', 'digits'):
        if not codes or any(not re.fullmatch(r'[0-9]{1,30}', code) for code in codes):
            raise ValueError('Ongeldige selectie van numerieke Rescodes.')
        literals = ', '.join(f"'{code}'" for code in codes)
        condition = f'Rescode IN ({literals})'
    else:
        if column not in ('Restype', 'Soort', 'Voertuig'):
            raise ValueError('Kies Rescode met digits of geef een voertuigcode op bij Restype, Soort of Voertuig.')
        if type(value) is int and 0 <= value <= 2147483647:
            literal = str(value)
        elif isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_ -]{0,29}', value):
            literal = f"'{value}'"
        else:
            raise ValueError('Ongeldige voertuigcode.')
        condition = f'{column} = {literal}'
    plate = selection.get('plateColumn', 'Rescode')
    if plate not in ('Rescode', 'ExternalCode', 'omschr'):
        raise ValueError('Kies Rescode, ExternalCode of omschr als nummerplaatveld.')
    plate_field = 'omschr AS NummerplaatBron' if plate == 'omschr' else plate
    return (f'SELECT IDResource, {plate_field}, omschr, DatumVolgendeKeuring FROM RESOURCE '
            f'WHERE {condition} ORDER BY IDResource')


def read_vehicles(config, selection):
    codes = None
    if isinstance(selection, dict) and (selection.get('filterColumn'), selection.get('filterValue')) == ('Rescode', 'digits'):
        resources, truncated = read(config, RESOURCE_CODE_LIMIT, 'resource_codes')
        if truncated:
            raise ValueError('Het overzicht van resourcecodes is onvolledig.')
        codes = sorted({row['code'] for row in resources if re.fullmatch(r'[0-9]{1,30}', row['code'] or '')})
        if not codes:
            return []
        if len(codes) > VEHICLE_LIMIT:
            raise ValueError('Voertuigselectie bevat meer dan 200 codes.')
    rows, truncated = read(config, VEHICLE_LIMIT, 'vehicles', options=selection, vehicle_codes=codes)
    if truncated:
        raise ValueError('Voertuigselectie bevat meer dan 200 rijen.')
    vehicles = []
    seen = set()
    for row in rows:
        source_id = row['source_id']
        plate = row['plate']
        name = row['name'] or ''
        due = row['next_inspection'] or ''
        if not source_id or len(source_id) > 100 or source_id in seen or '\0' in source_id:
            raise ValueError('Voertuig-ID ontbreekt of komt meer dan één keer voor.')
        if selection.get('plateColumn') == 'omschr':
            try:
                plate = plate_from_description(name)
            except ValueError:
                plate = ''
        if (plate is None or (not plate and selection.get('plateColumn') != 'omschr')
                or len(plate) > 30 or len(name) > 150 or '\0' in plate or '\0' in name):
            raise ValueError('Een voertuig heeft ongeldige tekstvelden.')
        if due in ('00000000', '0000-00-00'):
            due = ''
        if re.fullmatch(r'[0-9]{8}', due):
            due = f'{due[:4]}-{due[4:6]}-{due[6:]}'
        if due:
            if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', due):
                raise ValueError('Ongeldige volgende keuringsdatum.')
            try:
                datetime.strptime(due, '%Y-%m-%d')
            except ValueError:
                raise ValueError('Ongeldige volgende keuringsdatum.') from None
        seen.add(source_id)
        vehicles.append(dict(source_id=source_id, plate=plate, name=name, next_inspection=due))
    return vehicles


def export_optional_vehicles(config_path):
    if not (config_path.parent / 'vehicle-options.json').exists():
        return None
    try:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'vehicles.json'
            subprocess.run([sys.executable, __file__, '--worker', '--mode', 'vehicles',
                            '--config', str(config_path), '--output', str(output)],
                           check=True, timeout=30)
            return json.loads(output.read_text())
    except (subprocess.SubprocessError, OSError, ValueError):
        print('Voertuigenexport mislukt. Controleer de voertuigselectie en de HFSQL-leesrechten.',
              file=sys.stderr, flush=True)
        return None


def normalize_column_name(value):
    """Remove HFSQL metadata padding, preserving invalid embedded characters."""
    if not isinstance(value, str) or len(value) > 1024:
        raise ValueError('Ongeldige PROJ-kolommetadata.')
    value = value.rstrip('\x00')
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,127}', value):
        raise ValueError('Ongeldige PROJ-kolommetadata.')
    return value


def describe_columns(lib, stmt, encoding):
    count = C.c_short()
    check(lib, lib.SQLNumResultCols(stmt, C.byref(count)), 'Kolommen tellen', 3, stmt)
    if not 1 <= count.value <= 4096:
        raise ValueError('Onverwacht aantal tabelkolommen.')
    describe = lib.SQLDescribeCol
    describe.argtypes = [C.c_void_p, C.c_ushort, C.c_void_p, C.c_short,
                         C.POINTER(C.c_short), C.POINTER(C.c_short), C.POINTER(C.c_size_t),
                         C.POINTER(C.c_short), C.POINTER(C.c_short)]
    describe.restype = C.c_short
    columns = []
    for index in range(1, count.value + 1):
        name = C.create_string_buffer(1024)
        length, kind, digits, nullable = C.c_short(), C.c_short(), C.c_short(), C.c_short()
        size = C.c_size_t()
        code = describe(stmt, index, name, len(name), C.byref(length), C.byref(kind),
                        C.byref(size), C.byref(digits), C.byref(nullable))
        check(lib, code, 'Kolomnaam lezen', 3, stmt)
        if code == 1 or not 0 < length.value < len(name):
            raise ValueError('Onvolledige kolomnaam; geen veldnamen geraden.')
        columns.append({'name': normalize_column_name(name.raw[:length.value].decode(encoding)),
                        'sql_type': kind.value, 'size': size.value})
    return columns


def audit_status(rows, export, status_column, truncated=False):
    """Compare record identities; statuses come from the current database read."""
    if truncated:
        raise ValueError('Auditbron afgekapt; volledigheid kan niet worden vastgesteld.')
    if (not isinstance(export, dict) or export.get('source') != 'plenion_hfsql_server'
            or not isinstance(export.get('projects'), list)):
        raise ValueError('Geen geldige readerexport; voer eerst ./plenion.sh read uit.')
    projects = export['projects']
    if type(export.get('count')) is not int or export['count'] != len(projects):
        raise ValueError('Exportteller komt niet overeen met de opgeslagen records.')
    if not isinstance(export.get('truncated'), bool):
        raise ValueError('De export bevat geen geldige afkappingsindicator.')

    def index(records, label):
        result, duplicates = {}, 0
        for row in records:
            if not isinstance(row, dict) or not isinstance(row.get('source_id'), str) or not row['source_id'].strip():
                raise ValueError(f'{label} bevat een ontbrekende record-ID.')
            if row['source_id'] in result:
                duplicates += 1
            result[row['source_id']] = row
        return result, duplicates

    source, source_duplicates = index(rows, 'Database')
    saved, export_duplicates = index(projects, 'Export')
    if source_duplicates:
        raise ValueError('De auditbron bevat dubbele record-IDs; geen betrouwbare vergelijking mogelijk.')
    for row in rows:
        if 'status' not in row or (row['status'] is not None and not isinstance(row['status'], str)):
            raise ValueError('Een statuswaarde ontbreekt of is ongeldig.')
    source_ids, export_ids = set(source), set(saved)
    missing, extra = source_ids - export_ids, export_ids - source_ids
    mismatched = {key for key in source_ids & export_ids if source[key].get('number') != saved[key].get('number')}
    database_counts = Counter(row['status'] for row in rows)
    exported_counts = Counter(source[key]['status'] for key in source_ids & export_ids)
    statuses = [{'status': status, 'database_records': database_counts[status],
                 'export_records': exported_counts[status],
                 'missing_records': database_counts[status] - exported_counts[status]}
                for status in sorted(database_counts, key=lambda value: (value is not None, value or ''))]
    complete = not (missing or extra or mismatched or export_duplicates or export['truncated'])
    return {'checked_at': datetime.now(timezone.utc).isoformat(),
            'export_fetched_at': export.get('fetched_at'), 'status_column': status_column,
            'status_basis': 'current_database_by_record_id', 'all_versions': True,
            'complete': complete, 'database_records': len(rows), 'export_records': len(projects),
            'export_truncated': export['truncated'], 'duplicate_export_ids': export_duplicates,
            'missing_records': len(missing), 'extra_records': len(extra),
            'changed_project_numbers': len(mismatched),
            'missing_id_examples': sorted(missing)[:20], 'extra_id_examples': sorted(extra)[:20],
            'statuses': statuses}


def attr(value):
    value = str(value)
    if any(c in value for c in ';\r\n\0'):
        raise ValueError('De HFSQL-verbinding ondersteunt hier geen puntkomma, NUL of regelovergang in een verbindingswaarde.')
    return value  # HFSQL expects bare server/port values; reject attribute separators above.


def odbc(library):
    lib = C.CDLL(library)
    h = C.c_void_p
    specs = {
        'SQLAllocHandle': [C.c_short, h, C.POINTER(h)],
        'SQLSetEnvAttr': [h, C.c_int, h, C.c_int],
        'SQLSetConnectAttr': [h, C.c_int, h, C.c_int],
        'SQLDriverConnect': [h, h, C.c_char_p, C.c_short, h, C.c_short, C.POINTER(C.c_short), C.c_ushort],
        'SQLGetInfo': [h, C.c_ushort, h, C.c_short, C.POINTER(C.c_short)],
        'SQLTables': [h, C.c_char_p, C.c_short, C.c_char_p, C.c_short, C.c_char_p, C.c_short, C.c_char_p, C.c_short],
        'SQLExecDirect': [h, C.c_char_p, C.c_int],
        'SQLFetch': [h],
        'SQLNumResultCols': [h, C.POINTER(C.c_short)],
        'SQLGetData': [h, C.c_ushort, C.c_short, h, C.c_ssize_t, C.POINTER(C.c_ssize_t)],
        'SQLGetDiagRec': [C.c_short, h, C.c_short, h, C.POINTER(C.c_int), h, C.c_short, C.POINTER(C.c_short)],
        'SQLFreeHandle': [C.c_short, h], 'SQLDisconnect': [h],
    }
    for name, args in specs.items():
        getattr(lib, name).argtypes = args
        getattr(lib, name).restype = C.c_short
    return lib


def check(lib, code, stage, kind=0, handle=None):
    if code in (0, 1):
        return
    state, native = C.create_string_buffer(6), C.c_int()
    message, size = C.create_string_buffer(2048), C.c_short()
    if handle:
        lib.SQLGetDiagRec(kind, handle, 1, state, C.byref(native), message, len(message), C.byref(size))
    # Driver messages can contain credentials. Expose only diagnostic codes.
    raise RuntimeError(f'{stage} mislukt (SQLSTATE {state.value.decode("ascii", "replace") or "onbekend"}, code {native.value}). '
                       'Controleer server, databasenaam, HFSQL-account en leesrechten op PROJ.')


def driver_check():
    lib = odbc(DRIVER)
    env = C.c_void_p()
    check(lib, lib.SQLAllocHandle(1, None, C.byref(env)), 'Driverinitialisatie')
    if env:
        lib.SQLFreeHandle(1, env)
    print('OK: officiële HFSQL-driver geladen en ODBC-omgeving aangemaakt.')


def version_info(lib, connection):
    versions = {}
    for key, info_type in (('odbcDbmsVersion', SQL_DBMS_VER), ('driverVersion', SQL_DRIVER_VER)):
        value, length = C.create_string_buffer(256), C.c_short()
        check(lib, lib.SQLGetInfo(connection, info_type, value, len(value), C.byref(length)),
              'HFSQL-versie opvragen', 2, connection)
        if not 0 < length.value < len(value):
            raise ValueError('ODBC gaf geen volledige versie terug.')
        versions[key] = value.value.decode('ascii').strip()
    return versions


def read(config, limit, mode="projects", status_column=None, table="PROJ", options=None, vehicle_codes=None):
    if mode not in ("projects", "databases", "tables", "columns", "audit", "statuses", "portal", "version", "vehicles", "resource_codes"):
        raise ValueError("Onbekende leesmodus.")
    portal_query, portal_names, _ = portal_selection(options or {})
    audit_query = status_query(status_column) if mode == 'audit' else None
    metadata_query = columns_query(table) if mode == 'columns' else None
    vehicles_query = vehicle_query(options, vehicle_codes) if mode == 'vehicles' else None
    if mode != 'columns' and table != 'PROJ':
        raise ValueError('Tabelkeuze is alleen beschikbaar voor kolommetadata.')
    if mode != "databases" and not config.get("database", "").strip():
        raise ValueError("Kies eerst een database: ./plenion.sh database")
    host, port = config['host'], int(config.get('port', 4900))
    if not 1 <= port <= 65535:
        raise ValueError('Ongeldige serverpoort.')
    print('Stap 1: netwerkpoort controleren...', flush=True)
    # Give a useful network error before entering the proprietary driver.
    with socket.create_connection((host, port), timeout=5):
        pass
    print('OK: netwerkpoort bereikbaar.', flush=True)
    settings = [
        ('DRIVER', DRIVER), ('Server Name', host), ('Server Port', port),
        ('UID', config['user']), ('PWD', config['password'])]
    if config.get('database'):
        settings.append(('Database', config['database']))
    connection = ';'.join(f'{k}={attr(v)}' for k, v in settings) + ';'
    if len(connection.encode()) > 30000:
        raise ValueError('Verbindingsconfiguratie te lang.')
    print('Stap 2: ODBC-manager laden...', flush=True)
    lib = odbc('libiodbc.so.2')
    print('OK: ODBC-manager geladen.', flush=True)
    env, dbc, stmt = C.c_void_p(), C.c_void_p(), C.c_void_p()
    connected = False
    try:
        print('Stap 3: ODBC-verbinding voorbereiden...', flush=True)
        check(lib, lib.SQLAllocHandle(1, None, C.byref(env)), 'ODBC-omgeving')
        check(lib, lib.SQLSetEnvAttr(env, 200, C.c_void_p(3), 0), 'ODBC-versie', 1, env)
        check(lib, lib.SQLAllocHandle(2, env, C.byref(dbc)), 'Verbinding aanmaken', 1, env)
        # Pre-setting SQL_ATTR_ACCESS_MODE blocks SQLDriverConnect with the
        # observed HFSQL 28 / Linux driver 31 combination. This reader only
        # issues the fixed SELECT or catalog calls below. Enforce read-only
        # permissions on the database account, not through this optional hint.
        print('Stap 4: verbindingsinstellingen voorbereid.', flush=True)
        # Driver 31 stalls under emulation with SQL_ATTR_LOGIN_TIMEOUT.
        # The supervising Python process enforces the total timeout instead.
        out, size = C.create_string_buffer(2048), C.c_short()
        print('Stap 5: HFSQL-driver laden en aanmelden bij de server...', flush=True)
        check(lib, lib.SQLDriverConnect(dbc, None, connection.encode(), -3, out, len(out), C.byref(size), 0), 'Aanmelden bij HFSQL', 2, dbc)
        connected = True
        print('OK: aangemeld bij HFSQL.', flush=True)
        if mode == 'version':
            return version_info(lib, dbc), False
        print('Stap 6: leesopdracht voorbereiden...', flush=True)
        check(lib, lib.SQLAllocHandle(3, dbc, C.byref(stmt)), 'Query aanmaken', 2, dbc)
        names = FIELDS
        if mode in ('projects', 'audit', 'columns', 'statuses', 'portal', 'vehicles', 'resource_codes'):
            print('Stap 7: leesquery uitvoeren...', flush=True)
            query = portal_query if mode == 'portal' else STATUSES_QUERY if mode == 'statuses' else (metadata_query if mode == 'columns' else (audit_query or QUERY))
            if mode == 'vehicles':
                query = vehicles_query
                names = VEHICLE_FIELDS
            elif mode == 'resource_codes':
                query = 'SELECT Rescode FROM RESOURCE'
                names = ('code',)
            check(lib, lib.SQLExecDirect(stmt, query.encode(), -3), 'Voertuigen lezen' if mode in ('vehicles', 'resource_codes') else 'Projecten lezen', 3, stmt)
            if mode == 'columns':
                return describe_columns(lib, stmt, config.get('encoding', 'utf-8')), False
            if mode == 'portal':
                names = portal_names
            if mode == 'statuses':
                names = STATUS_FIELDS
            if mode == 'audit':
                names = ('source_id', 'number', 'status')
        else:
            print('Stap 7: metadata opvragen...', flush=True)
            names = ('database', 'schema', 'table', 'type', 'remarks')
            if mode == 'databases':
                # Standard ODBC SQL_ALL_CATALOGS. Support depends on the driver/server.
                code = lib.SQLTables(stmt, b'%', -3, b'', 0, b'', 0, b'', 0)
            else:
                code = lib.SQLTables(stmt, None, 0, None, 0, b'%', -3, b'TABLE,VIEW', -3)
            check(lib, code, 'Databaseoverzicht (mogelijk niet ondersteund)' if mode == 'databases' else 'Tabellen opvragen', 3, stmt)
        count = C.c_short()
        check(lib, lib.SQLNumResultCols(stmt, C.byref(count)), 'Kolommen lezen', 3, stmt)
        if count.value < len(names) or (mode in ('projects', 'audit', 'statuses', 'portal', 'vehicles', 'resource_codes') and count.value != len(names)):
            raise ValueError('De leesquery levert onverwachte kolommen op.')
        print('Stap 8: resultaat ophalen...', flush=True)
        rows, total = [], 0
        while True:
            code = lib.SQLFetch(stmt)
            if code == 100:
                return rows, False
            check(lib, code, 'Project lezen', 3, stmt)
            if len(rows) == limit:
                return rows, True
            row = {}
            for i, field in enumerate(names, 1):
                buf, size = C.create_string_buffer(65536), C.c_ssize_t()
                code = lib.SQLGetData(stmt, i, 1, buf, len(buf), C.byref(size))
                check(lib, code, 'Projectveld lezen', 3, stmt)
                if size.value == -1:
                    row[field] = None
                elif code == 1 or size.value < 0 or size.value >= len(buf):
                    raise ValueError('Onvolledig projectveld; vorig bestand blijft bewaard.')
                else:
                    total += size.value
                    if total > 20 * 1024 * 1024:
                        raise ValueError('Resultaat groter dan 20 MB; export gestopt.')
                    try:
                        value = buf.raw[:size.value].decode(config.get('encoding', 'utf-8'))
                        row[field] = value if mode == 'audit' and field == 'status' else value.strip()
                    except (UnicodeDecodeError, LookupError):
                        raise ValueError(
                            f'Tekstcodering ongeldig voor veld {field}; controleer de broncodering en gebruik '
                            './plenion.sh encoding (bijvoorbeeld cp1252 voor een Windows-1252-bron). '
                            'Vorig bestand blijft bewaard.') from None
            rows.append(row)
    except RuntimeError as exc:
        print(f'Leesfout vóór afsluiten: {exc}', file=sys.stderr, flush=True)
        raise
    finally:
        print('Stap 9: verbinding afsluiten...', flush=True)
        if stmt: lib.SQLFreeHandle(3, stmt)
        if connected: lib.SQLDisconnect(dbc)
        if dbc: lib.SQLFreeHandle(2, dbc)
        if env: lib.SQLFreeHandle(1, env)
        print('OK: verbinding afgesloten.', flush=True)


def save(path, payload):
    path = Path(path)
    fd, temp = tempfile.mkstemp(prefix='.projects-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp): os.unlink(temp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--mode', choices=('projects', 'databases', 'tables', 'columns', 'audit', 'statuses', 'portal', 'version', 'vehicles'), default='projects')
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--config', default='/data/connection.json')
    parser.add_argument('--output')
    parser.add_argument('--status-column')
    parser.add_argument('--table', help='Tabelnaam voor --mode columns; standaard PROJ')
    parser.add_argument('--export', default='/data/projects.json', help='Bestaande export voor de audit')
    parser.add_argument('--limit', type=int, default=20000)
    args = parser.parse_args()
    if not 1 <= args.limit <= 20000:
        parser.error('--limit moet tussen 1 en 20000 liggen')
    if args.mode == 'audit':
        try:
            status_query(args.status_column)
        except ValueError as error:
            parser.error(str(error))
    elif args.status_column:
        parser.error('--status-column hoort bij --mode audit')
    if args.table is not None:
        if args.mode != 'columns':
            parser.error('--table hoort alleen bij --mode columns')
        try:
            columns_query(args.table)
        except ValueError as error:
            parser.error(str(error))
    # Supervise a separate process: a native driver can block Python signal handlers.
    if not args.worker:
        try:
            timeout = 120 if args.mode == 'portal' else 90
            result = subprocess.run([sys.executable, __file__, '--worker', *sys.argv[1:]], timeout=timeout)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f'Geen resultaat binnen {timeout} seconden; reader gestopt. Vorig bestand blijft bewaard.')
        raise SystemExit(result.returncode)
    if args.check:
        driver_check()
        return
    config = json.loads(Path(args.config).read_text())
    if args.mode == 'version':
        versions, _ = read(config, 1, 'version')
        print(json.dumps(versions))
        return
    if args.mode == 'columns':
        table = args.table or 'PROJ'
        columns, _ = read(config, 2000, 'columns', table=table)
        if args.output:
            target = Path(args.output)
            if target.resolve() == Path(args.config).resolve():
                raise ValueError('Kolommetadata mag configuratie niet overschrijven.')
            save(target, {'table': table, 'columns': [c['name'] for c in columns], 'observedAt': datetime.now(timezone.utc).isoformat()})
        print(f'{table}-kolommen (geen tabelinhoud gelezen):')
        for column in columns:
            print(column['name'])
        return
    if args.mode == 'vehicles':
        config_path = Path(args.config)
        options_path = config_path.parent / 'vehicle-options.json'
        if not options_path.exists():
            raise ValueError('Stel eerst data/vehicle-options.json in.')
        vehicles = read_vehicles(config, json.loads(options_path.read_text()))
        if args.output:
            save(Path(args.output), vehicles)
        else:
            print('Nummerplaat | Omschrijving | Volgende keuring')
            for vehicle in vehicles:
                print(' | '.join(json.dumps(vehicle[field], ensure_ascii=False) for field in ('plate', 'name', 'next_inspection')))
        print(f'OK: {len(vehicles)} voertuigen gelezen.', flush=True)
        return
    if args.mode == 'portal':
        output = Path(args.output or '/data/portal-projects.json')
        if output.resolve() in {Path(args.config).resolve(), (Path(args.config).parent / 'projects.json').resolve()}:
            raise ValueError('Portaalexport mag de configuratie of basisexport niet overschrijven.')
        options_path = Path(args.config).parent / 'reader-options.json'
        options = json.loads(options_path.read_text()) if options_path.exists() else {}
        _, _, extra_columns = portal_selection(options)
        rows, truncated = read(config, args.limit, 'portal', options=options)
        if truncated:
            raise ValueError('Portaalexport afgekapt; vorig bestand blijft bewaard.')
        for row in rows:
            if extra_columns:
                row['extra_fields'] = {c: row.pop('extra_' + c) for c in extra_columns}
                if any(v is not None and len(v) > 16000 for v in row['extra_fields'].values()):
                    raise ValueError('Extra bronveld groter dan 16000 tekens; export gestopt.')
            for field in ('revision_closed', 'out_of_wip', 'is_project_map'):
                if row[field] not in ('0', '1'):
                    raise ValueError(f'Onbekende vinkjeswaarde voor {field}; export gestopt, vorig bestand blijft bewaard.')
        payload = {'schema_version': 3, 'source': 'plenion_reader_projects',
                   'selection': project_filter(options.get('projectFilter')), 'config_revision': options.get('revision'),
                   'fetched_at': datetime.now(timezone.utc).isoformat(),
                   'count': len(rows), 'truncated': False, 'projects': rows}
        vehicles = export_optional_vehicles(Path(args.config))
        if vehicles is not None:
            payload['vehicles'] = vehicles
        save(output, payload)
        print(f'OK: {len(rows)} projectrecords met bronstatus opgeslagen in {output}.')
        return
    if args.mode == 'statuses':
        output = Path(args.output or '/data/project-statuses.json')
        protected = (Path(args.export), Path(args.config), Path(args.config).parent / 'projects.json')
        if output.resolve() in {path.resolve() for path in protected}:
            raise ValueError('Statusoverzicht mag de export of configuratie niet overschrijven.')
        rows, truncated = read(config, min(args.limit, 2000), 'statuses')
        if truncated or not rows:
            raise ValueError('Geen volledig PRS-statusoverzicht ontvangen; vorig bestand blijft bewaard.')
        ids = set()
        for row in rows:
            key = row.get('status_id')
            if not key or key in ids or not row.get('label'):
                raise ValueError('Ontbrekende of dubbele status-ID of lege omschrijving; vorig bestand blijft bewaard.')
            ids.add(key)
        save(output, {'source': 'plenion_hfsql_server', 'database': config.get('database'),
                      'source_table': 'WERK', 'type': 'PRS',
                      'fetched_at': datetime.now(timezone.utc).isoformat(),
                      'count': len(rows), 'statuses': rows})
        print('Status-ID | Code | Omschrijving')
        for row in rows:
            print(' | '.join(json.dumps(row[field], ensure_ascii=True) for field in STATUS_FIELDS))
        print(f'OK: {len(rows)} projectstatussen opgeslagen in {output}. Projectexport niet gewijzigd.')
        return
    if args.mode == 'audit':
        output = Path(args.output or '/data/audit-status.json')
        export_path = Path(args.export)
        if output.resolve() in (export_path.resolve(), Path(args.config).resolve()):
            raise ValueError('Auditrapport mag de export of configuratie niet overschrijven.')
        export = json.loads(export_path.read_text(encoding='utf-8'))
        rows, truncated = read(config, args.limit, 'audit', args.status_column)
        report = audit_status(rows, export, args.status_column, truncated)
        report['database'] = config.get('database')
        save(output, report)
        print('Statuswaarde | Database | Export-IDs aanwezig | Ontbrekend')
        for row in report['statuses']:
            print(f'{json.dumps(row["status"], ensure_ascii=True)} | {row["database_records"]} | '
                  f'{row["export_records"]} | {row["missing_records"]}')
        print(f'Totaal: database {report["database_records"]}; export {report["export_records"]}; '
              f'ontbrekend {report["missing_records"]}; extra {report["extra_records"]}; '
              f'dubbele export-IDs {report["duplicate_export_ids"]}; '
              f'gewijzigde projectnummers {report["changed_project_numbers"]}.')
        print('Controleert alle records/versies. Statuswaarden komen uit de database op het controlemoment.')
        print(('OK: alle record-IDs en projectnummers komen overeen.' if report['complete'] else
               'AFWIJKING: export is onvolledig, afgekapt of verschilt van de huidige database.') + f' Rapport: {output}')
        if not report['complete']:
            raise SystemExit(2)
        return
    if args.mode != 'projects':
        try:
            rows, truncated = read(config, 2000, args.mode)
        except RuntimeError as exc:
            if args.mode == 'databases':
                raise RuntimeError(str(exc) + ' Catalogusopvraging kan een ingestelde database vereisen of niet ondersteund zijn. Gebruik ./plenion.sh database als je de naam kent.') from exc
            raise
        key = 'database' if args.mode == 'databases' else 'table'
        values = sorted({row[key] for row in rows if row.get(key)})
        if not values:
            raise RuntimeError('Geen namen ontvangen. Dat betekent niet dat er geen databases zijn. De driver of accountrechten kunnen opsommen beperken; vul de exacte databasenaam in via ./plenion.sh database.')
        print('Beschikbare namen volgens de driver:')
        for value in values:
            print(json.dumps(value, ensure_ascii=False))
        if truncated:
            print('Let op: overzicht beperkt tot 2000 records.')
        return
    rows, truncated = read(config, args.limit)
    output = args.output or '/data/projects.json'
    save(output, {'source': 'plenion_hfsql_server', 'fetched_at': datetime.now(timezone.utc).isoformat(),
                      'count': len(rows), 'truncated': truncated, 'projects': rows})
    print(f'OK: {len(rows)} projectrecords opgeslagen in {output}.' + (' Dit is een beperkte selectie.' if truncated else ''))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print(f'Fout: {exc}', file=sys.stderr)
        sys.exit(1)

