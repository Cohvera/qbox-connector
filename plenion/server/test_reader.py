import json
from pathlib import Path
import tempfile
import subprocess
import unittest
from unittest.mock import patch
import reader

class ReaderTests(unittest.TestCase):
    def test_numeric_rescodes_select_vehicles_even_without_a_plate_in_the_description(self):
        selection = {'filterColumn': 'Rescode', 'filterValue': 'digits', 'plateColumn': 'omschr'}
        codes = [{'code': '0012'}, {'code': '34'}, {'code': 'EMP5'}, {'code': ''}, {'code': None}]
        vehicles = [dict(source_id='9', plate='', name='Bestelwagen', next_inspection='')]
        with patch('reader.read', side_effect=[(codes, False), (vehicles, False)]) as read:
            self.assertEqual(reader.read_vehicles({}, selection), vehicles)
            self.assertEqual(read.call_args_list[0].args, ({}, reader.RESOURCE_CODE_LIMIT, 'resource_codes'))
            self.assertEqual(read.call_args.kwargs['vehicle_codes'], ['0012', '34'])
        self.assertIn("WHERE Rescode IN ('0012', '34')", reader.vehicle_query(selection, ['0012', '34']))

    def test_vehicle_plate_can_be_read_from_a_description(self):
        selection = {'filterColumn': 'Restype', 'filterValue': 2, 'plateColumn': 'omschr'}
        self.assertIn('omschr AS NummerplaatBron', reader.vehicle_query(selection))
        name = 'Bestelwagen 1-ABC-123'
        row = dict(source_id='1', plate=name, name=name, next_inspection='')
        with patch('reader.read', return_value=([row], False)):
            self.assertEqual(reader.read_vehicles({}, selection), [{**row, 'plate': '1-ABC-123'}])
        self.assertEqual(reader.plate_from_description('Aanhangwagen QDEF456'), 'Q-DEF-456')
        self.assertEqual(reader.plate_from_description('1 ABC 123 / 1ABC123'), '1-ABC-123')
        with self.assertRaises(ValueError):
            reader.plate_from_description('1-ABC-123 of 2-DEF-456')
        with self.assertRaises(ValueError):
            reader.plate_from_description('Bestelwagen zonder plaat')

    def test_vehicle_reader_selects_only_confirmed_resources_and_normalizes_date(self):
        selection = {'filterColumn': 'Restype', 'filterValue': 2, 'plateColumn': 'Rescode'}
        self.assertEqual(reader.vehicle_query(selection),
                         'SELECT IDResource, Rescode, omschr, DatumVolgendeKeuring FROM RESOURCE WHERE Restype = 2 ORDER BY IDResource')
        with self.assertRaises(ValueError):
            reader.vehicle_query({**selection, 'filterValue': "' OR 1=1"})
        with self.assertRaises(ValueError):
            reader.vehicle_query({**selection, 'plateColumn': 'APP_Paswoord'})
        row = dict(source_id='1', plate='1-TEST-001', name='Voorbeeldwagen', next_inspection='20271207')
        with patch('reader.read', return_value=([row], False)):
            self.assertEqual(reader.read_vehicles({}, selection), [{**row, 'next_inspection': '2027-12-07'}])
        with patch('reader.read', return_value=([row], True)):
            with self.assertRaises(ValueError):
                reader.read_vehicles({}, selection)

    def test_connection_values_cannot_inject_attributes(self):
        self.assertEqual(reader.attr('normal-value'), 'normal-value')
        with self.assertRaises(ValueError): reader.attr('a};PWD=other')
        with self.assertRaises(ValueError): reader.attr('bad\0value')

    def test_atomic_private_output_and_previous_file_survives_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'projects.json'
            reader.save(path, {'projects': [{'name': 'Énergie'}]})
            original = path.read_bytes()
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with patch('reader.os.replace', side_effect=OSError('test')):
                with self.assertRaises(OSError): reader.save(path, {'projects': []})
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(len(list(Path(directory).iterdir())), 1)

    def test_reject_invalid_port_before_connecting(self):
        with self.assertRaises(ValueError): reader.read({'host': 'localhost', 'port': 99999, 'database': 'test'}, 5)

    def test_projects_need_database_before_any_network_call(self):
        with patch('reader.socket.create_connection') as connect:
            with self.assertRaisesRegex(ValueError, 'Kies eerst'):
                reader.read({'host': 'localhost', 'database': ''}, 5)
            connect.assert_not_called()

    def test_login_without_preconnection_access_mode_still_uses_fixed_select(self):
        from unittest.mock import MagicMock
        lib = MagicMock()
        pending_attributes = []
        for name in ('SQLAllocHandle', 'SQLSetEnvAttr', 'SQLExecDirect'):
            getattr(lib, name).return_value = 0
        def set_attribute(handle, attribute, value, length):
            pending_attributes.append(attribute)
            return 0
        def connect(*args):
            # Model the observed driver/manager combination: the manager
            # accepts the option, but applying it during login blocks.
            if 101 in pending_attributes:
                raise RuntimeError('Access mode set before login blocks this driver')
            return 0
        def columns(stmt, count):
            count._obj.value = len(reader.FIELDS)
            return 0
        lib.SQLSetConnectAttr.side_effect = set_attribute
        lib.SQLDriverConnect.side_effect = connect
        lib.SQLNumResultCols.side_effect = columns
        lib.SQLFetch.return_value = 100
        with patch('reader.socket.create_connection'), patch('reader.odbc', return_value=lib):
            rows, truncated = reader.read(
                {'host': 'localhost', 'database': 'fixture', 'user': 'reader', 'password': 'test'}, 5)
        self.assertEqual(rows, [])
        self.assertFalse(truncated)
        lib.SQLExecDirect.assert_called_once()
        self.assertEqual(lib.SQLExecDirect.call_args.args[1], reader.QUERY.encode())
        self.assertTrue(reader.QUERY.startswith('SELECT '))

    def test_version_reads_engine_and_driver_metadata_without_sql(self):
        from unittest.mock import MagicMock

        lib = MagicMock()
        for name in ('SQLAllocHandle', 'SQLSetEnvAttr', 'SQLDriverConnect'):
            getattr(lib, name).return_value = 0

        def get_info(connection, info_type, output, capacity, length):
            value = {18: b'28.0.123.4', 7: b'31.0.6017.0'}[info_type]
            output.value = value
            length._obj.value = len(value)
            return 0

        lib.SQLGetInfo.side_effect = get_info
        config = {'host': 'replica', 'database': 'data_Warco', 'user': 'reader', 'password': 'test'}
        with patch('reader.socket.create_connection'), patch('reader.odbc', return_value=lib):
            versions, truncated = reader.read(config, 1, 'version')
        self.assertEqual(versions, {'odbcDbmsVersion': '28.0.123.4', 'driverVersion': '31.0.6017.0'})
        self.assertFalse(truncated)
        lib.SQLExecDirect.assert_not_called()
        lib.SQLDisconnect.assert_called_once()

    def test_catalog_uses_metadata_and_never_project_query(self):
        import ctypes as C
        from unittest.mock import MagicMock
        lib = MagicMock()
        for name in ('SQLAllocHandle', 'SQLSetEnvAttr', 'SQLSetConnectAttr', 'SQLDriverConnect', 'SQLTables'):
            getattr(lib, name).return_value = 0
        def cols(stmt, value):
            value._obj.value = 5
            return 0
        lib.SQLNumResultCols.side_effect = cols
        lib.SQLFetch.side_effect = [0, 100]
        def field(stmt, index, kind, buf, length, size):
            if index == 1:
                buf.value = b'actual_catalog'
                size._obj.value = len(buf.value)
            else:
                size._obj.value = -1
            return 0
        lib.SQLGetData.side_effect = field
        with patch('reader.socket.create_connection'), patch('reader.odbc', return_value=lib):
            rows, truncated = reader.read({'host': 'localhost', 'user': 'reader', 'password': 'test'}, 10, 'databases')
        self.assertEqual(rows[0]['database'], 'actual_catalog')
        self.assertFalse(truncated)
        lib.SQLExecDirect.assert_not_called()
        self.assertEqual(lib.SQLTables.call_args.args[1:], (b'%', -3, b'', 0, b'', 0, b'', 0))
        self.assertNotIn(b'Database=', lib.SQLDriverConnect.call_args.args[2])

    def encoded_project_driver(self, name):
        from unittest.mock import MagicMock
        lib = MagicMock()
        for function in ('SQLAllocHandle', 'SQLSetEnvAttr', 'SQLDriverConnect', 'SQLExecDirect'):
            getattr(lib, function).return_value = 0
        def columns(stmt, count):
            count._obj.value = len(reader.FIELDS)
            return 0
        values = [b'1', b'123', b'42', name, b'Project', b'2026-10-18']
        def field(stmt, index, kind, buf, length, size):
            buf.value = values[index - 1]
            size._obj.value = len(buf.value)
            return 0
        lib.SQLNumResultCols.side_effect = columns
        lib.SQLFetch.side_effect = [0, 100]
        lib.SQLGetData.side_effect = field
        return lib

    def test_cp1252_source_keeps_accents_euro_and_quotes_in_utf8_json(self):
        text = 'Caf\u00e9 \u20ac \u201cProject\u201d'
        lib = self.encoded_project_driver(text.encode('cp1252'))
        config = {'host': 'localhost', 'database': 'fixture', 'user': 'reader',
                  'password': 'test', 'encoding': 'cp1252'}
        with patch('reader.socket.create_connection'), patch('reader.odbc', return_value=lib):
            rows, truncated = reader.read(config, 5)
        self.assertEqual(rows[0]['name'], text)
        self.assertFalse(truncated)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'projects.json'
            reader.save(path, {'projects': rows})
            self.assertEqual(json.loads(path.read_bytes().decode('utf-8'))['projects'][0]['name'], text)

    def test_utf8_default_still_rejects_cp1252_without_exposing_field_data(self):
        lib = self.encoded_project_driver(b'private-caf\xe9')
        config = {'host': 'localhost', 'database': 'fixture', 'user': 'reader', 'password': 'test'}
        with patch('reader.socket.create_connection'), patch('reader.odbc', return_value=lib):
            with self.assertRaisesRegex(ValueError, './plenion.sh encoding') as error:
                reader.read(config, 5)
        self.assertNotIn('private', str(error.exception))

    def test_blocked_driver_is_reported_by_supervisor(self):
        with patch('sys.argv', ['reader.py']), patch('reader.subprocess.run', side_effect=subprocess.TimeoutExpired('reader', 90)):
            with self.assertRaisesRegex(RuntimeError, '90 seconden'):
                reader.main()


    def test_portal_command_accepts_parent_ids_document_types_and_versions(self):
        row = dict(zip(reader.PORTAL_FIELDS, [
            '12001', '1809642', 'Project', 'Omschrijving', '31701', '07',
            '07 - In Uitvoering', '0', '0', '11392', '0', '601', '3']))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config, output = root/'connection.json', root/'portal-projects.json'
            config.write_text('{}')
            args = ['reader.py', '--worker', '--mode', 'portal',
                    '--config', str(config), '--output', str(output)]
            with patch('sys.argv', args), patch('reader.read', return_value=([row], False)):
                reader.main()
            saved = json.loads(output.read_text())
            self.assertEqual(saved['schema_version'], 3)
            self.assertEqual(saved['projects'][0], row)
            original = output.read_bytes()
            for field in ('revision_closed', 'out_of_wip', 'is_project_map'):
                with patch('sys.argv', args), patch('reader.read', return_value=([{**row, field: '2'}], False)):
                    with self.assertRaisesRegex(ValueError, field):
                        reader.main()
                self.assertEqual(output.read_bytes(), original)

    def test_portal_query_keeps_all_statuses_and_closed_roots_with_documents(self):
        # Execute the actual portable SELECT against a fixture, not a rewritten filter.
        import sqlite3
        with sqlite3.connect(':memory:') as db:
            db.execute("CREATE TABLE WERK (WECLEUNIK INTEGER, CODE TEXT, OMSCHR1 TEXT, TYPE TEXT)")
            db.executemany("INSERT INTO WERK VALUES (?,?,?,?)", [
                (1,'07','In uitvoering','PRS'), (2,'04','Verloren','PRS'),
                (3,'09','Gefactureerd','PRS'), (4,'02','Offerte','PRS')])
            db.execute("""CREATE TABLE PROJ (
                IDProj INTEGER, projnr TEXT, Naam TEXT, oms TEXT, STAT INTEGER,
                VersieAf INTEGER, UITWIP INTEGER, IDProjectMap INTEGER,
                ProjectMap INTEGER, BSRTCD INTEGER, VersieNr INTEGER, DatCre TEXT, CDATUM TEXT, DatumPlanning TEXT, Deadline TEXT, Oplevering TEXT, StatDat TEXT, DATUMUITWIP TEXT, DatumVerkocht TEXT, FAK_FakNr TEXT, FAK_CDatum TEXT, FAK_AfDatum TEXT)""")
            # 1 active, 2 lost, 3 invoiced, 4 quote, 5 unknown, 6 orphan.
            records = [(1,1,0),(2,2,0),(3,3,0),(4,4,0),(5,99,0),(6,1,999),
                       (7,1,0),(8,1,7),(11,2,1),(12,3,1),(13,1,2),(14,1,3),(15,2,4),
                       (16,99,1),(17,4,1)]
            for ident, status, parent in records:
                db.execute("INSERT INTO PROJ (IDProj,projnr,Naam,oms,STAT,VersieAf,UITWIP,IDProjectMap,ProjectMap,BSRTCD,VersieNr) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (ident,str(ident),'Same name','Description',status,
                            1 if ident in (7,12) else 0,1 if ident==3 else 0,parent,int(parent==0),600,1))
            ids = [row[0] for row in db.execute(reader.PORTAL_QUERY)]
            self.assertEqual(ids,[1,2,3,4,5,11,12,13,14,15,16,17])
            # Lost/invoiced offers of a retained project (including old versions) survive.
            self.assertIn(11,ids)
            self.assertIn(12,ids)
            # Lost and invoiced parents remain available to Portal.
            self.assertIn(13,ids)
            self.assertIn(14,ids)

    def test_portal_export_has_no_status_or_company_filter(self):
        lib = self.encoded_project_driver(b'unused')
        lib.SQLNumResultCols.side_effect = lambda stmt, count: (setattr(count._obj, 'value', len(reader.PORTAL_FIELDS)) or 0)
        values = [b'12', b'123', b'Name', b'Description', b'31698', b'02', b'02 - Offerte', b'0', b'0', b'0', b'1', b'600', b'1'] + [b''] * 11
        def field(stmt, index, kind, buf, length, size):
            buf.value = values[index - 1]
            size._obj.value = len(buf.value)
            return 0
        lib.SQLGetData.side_effect = field
        with patch('reader.socket.create_connection'), patch('reader.odbc', return_value=lib):
            rows, truncated = reader.read(
                {'host': 'localhost', 'database': 'fixture', 'user': 'reader', 'password': ''}, 20000, 'portal')
        self.assertEqual(rows[0]['status_code'], '02')
        self.assertFalse(truncated)
        query = lib.SQLExecDirect.call_args.args[1].decode()
        self.assertIn('LEFT JOIN WERK', query)
        self.assertNotIn("W.CODE='07'", query)
        self.assertIn("LEFT JOIN PROJ M ON P.IDProjectMap=M.IDProj", query)
        self.assertIn("P.ProjectMap=1", query)

    def test_status_lookup_reads_only_project_status_labels(self):
        lib = self.encoded_project_driver(b'unused')
        lib.SQLNumResultCols.side_effect = lambda stmt, count: (setattr(count._obj, 'value', 3) or 0)
        values = [b'52900', b'07', b'In uitvoering']
        def field(stmt, index, kind, buf, length, size):
            buf.value = values[index - 1]
            size._obj.value = len(buf.value)
            return 0
        lib.SQLGetData.side_effect = field
        with patch('reader.socket.create_connection'), patch('reader.odbc', return_value=lib):
            rows, truncated = reader.read(
                {'host': 'localhost', 'database': 'fixture', 'user': 'reader', 'password': ''}, 2000, 'statuses')
        self.assertEqual(rows, [{'status_id': '52900', 'code': '07', 'label': 'In uitvoering'}])
        self.assertFalse(truncated)
        self.assertEqual(lib.SQLExecDirect.call_args.args[1],
                         b"SELECT WECLEUNIK,CODE,OMSCHR1 FROM WERK WHERE TYPE='PRS' ORDER BY WECLEUNIK")
        lib.SQLTables.assert_not_called()

    def test_status_report_preserves_export_and_rejects_incomplete_lookup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config, export, output = root/'connection.json', root/'projects.json', root/'project-statuses.json'
            config.write_text('{"database":"fixture"}')
            export.write_text('original projects')
            args = ['reader.py', '--worker', '--mode', 'statuses', '--config', str(config),
                    '--export', str(export), '--output', str(output)]
            valid = [{'status_id': '52900', 'code': '07', 'label': 'In uitvoering'}]
            with patch('sys.argv', args), patch('reader.read', return_value=(valid, False)):
                reader.main()
            original = output.read_bytes()
            for rows, truncated in [(valid, True), ([], False), (valid * 2, False),
                                    ([{'status_id': '1', 'code': None, 'label': None}], False)]:
                with patch('sys.argv', args), patch('reader.read', return_value=(rows, truncated)):
                    with self.assertRaises(ValueError):
                        reader.main()
                self.assertEqual(output.read_bytes(), original)
            self.assertEqual(export.read_text(), 'original projects')
            with patch('sys.argv', args[:-1] + [str(export)]), patch('reader.read') as read:
                with self.assertRaises(ValueError):
                    reader.main()
                read.assert_not_called()


    def test_extra_columns_do_not_change_selection_or_required_fields(self):
        price_query, price_names, price_columns = reader.portal_selection({'selectedColumns':['CalcPrijs']})
        self.assertIn(',P.CalcPrijs FROM ', price_query)
        self.assertEqual(price_names[-1], 'extra_CalcPrijs')
        self.assertEqual(price_columns, ['CalcPrijs'])
        query, names, columns = reader.portal_selection({'selectedColumns':['MEMO','A_PC']})
        self.assertEqual(query.split(' FROM ',1)[1],reader.PORTAL_QUERY.split(' FROM ',1)[1])
        self.assertEqual(names[:len(reader.PORTAL_FIELDS)],reader.PORTAL_FIELDS)
        self.assertEqual(columns,['A_PC','MEMO'])
        self.assertIn(',P.A_PC,P.MEMO FROM ',query)
        self.assertEqual(reader.portal_selection({})[0],reader.PORTAL_QUERY)
        for invalid in [['*'],['IDProj; DROP TABLE PROJ'],['MEMO','MEMO'],['APP_Paswoord']]:
            with self.assertRaises(ValueError):
                reader.portal_selection({'selectedColumns':invalid})

    def test_extra_values_are_nested_in_export(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            config=root/'connection.json';config.write_text('{}')
            (root/'reader-options.json').write_text('{"selectedColumns":["CalcPrijs","MEMO"]}')
            output=root/'export.json'
            row={'revision_closed':'0','out_of_wip':'0','is_project_map':'1','extra_MEMO':'notitie','extra_CalcPrijs':'82208.30'}
            with patch('sys.argv',['reader.py','--worker','--mode','portal','--config',str(config),'--output',str(output)]),patch('reader.read',return_value=([row],False)):
                reader.main()
            exported=json.loads(output.read_text())
            self.assertEqual(exported['projects'][0]['extra_fields'],{'CalcPrijs':'82208.30','MEMO':'notitie'})
            self.assertNotIn('extra_MEMO',exported['projects'][0])



    def test_status_and_wip_filter_roots_but_preserve_all_children(self):
        import sqlite3
        import re
        db=sqlite3.connect(':memory:')
        columns=set(re.findall(r'[PM]\.([A-Za-z0-9_]+)',reader.PORTAL_QUERY))
        integer={'IDProj','IDProjectMap','ProjectMap','VersieAf','UITWIP','STAT'}
        db.execute('CREATE TABLE PROJ ('+','.join(c+(' INTEGER' if c in integer else ' TEXT') for c in columns)+')')
        db.execute('CREATE TABLE WERK (WECLEUNIK INTEGER, CODE TEXT, OMSCHR1 TEXT, TYPE TEXT)')
        db.executemany('INSERT INTO WERK VALUES (?,?,?,?)',[(100,'07','Uitvoering','PRS'),(200,'09','Gefactureerd','PRS')])
        db.executemany('INSERT INTO PROJ (IDProj,IDProjectMap,ProjectMap,VersieAf,UITWIP,STAT) VALUES (?,?,?,?,?,?)',[
            (1,0,1,0,0,100),(2,0,1,0,1,200),(3,0,1,0,1,100),
            (11,1,0,1,1,200),(12,2,0,0,0,100),(13,3,0,0,0,200),
            (20,999,0,0,0,100),(21,0,0,0,0,100)])
        for codes,wip,expected in [(['07'],'off',[1,11]),(['09'],'any',[2,12]),([], 'on',[2,3,12,13]),(['07','09'],'off',[1,11]),([], 'any',[1,2,3,11,12,13])]:
            query,_,_=reader.portal_selection({'projectFilter':{'statusCodes':codes,'outOfWip':wip}})
            self.assertEqual([r[0] for r in db.execute(query)],expected)
        db.execute("INSERT INTO WERK VALUES (300,'02','Offerte','PRS')")
        db.execute("UPDATE WERK SET CODE='02' WHERE WECLEUNIK=100")
        db.execute('UPDATE PROJ SET STAT=300 WHERE IDProj=3')
        for ids,wip,expected in [(['100'],'any',[1,11]),(['300'],'any',[3,13]),(['100','300'],'off',[1,11])]:
            query,_,_=reader.portal_selection({'projectFilter':{'statusCodes':[],'statusIds':ids,'outOfWip':wip}})
            self.assertEqual([r[0] for r in db.execute(query)],expected)
        for ids in [["100) OR 1=1"],['100','100'],[100],['0']]:
            with self.assertRaises(ValueError):reader.project_filter({'statusCodes':[],'statusIds':ids,'outOfWip':'any'})
        db.close()

    def test_relationship_filter_uses_root_numbers_and_keeps_children(self):
        import sqlite3
        import re
        db = sqlite3.connect(':memory:')
        columns = set(re.findall(r'[PM]\.([A-Za-z0-9_]+)', reader.PORTAL_QUERY)) | {'IDProsPect', 'KLCLEUNIK'}
        integer = {'IDProj', 'IDProjectMap', 'ProjectMap', 'VersieAf', 'UITWIP', 'STAT', 'IDProsPect', 'KLCLEUNIK'}
        db.execute('CREATE TABLE PROJ (' + ','.join(c + (' INTEGER' if c in integer else ' TEXT') for c in columns) + ')')
        db.execute('CREATE TABLE WERK (WECLEUNIK INTEGER, CODE TEXT, OMSCHR1 TEXT, TYPE TEXT)')
        db.execute("INSERT INTO WERK VALUES (100,'07','Uitvoering','PRS')")
        db.executemany('INSERT INTO PROJ (IDProj,IDProjectMap,ProjectMap,VersieAf,UITWIP,STAT,IDProsPect,KLCLEUNIK) VALUES (?,?,?,?,?,?,?,?)', [
            (1,0,1,0,0,100,42,0), (2,0,1,0,0,100,0,55),
            (3,0,1,0,1,100,42,55), (4,0,1,0,0,100,None,None),
            (11,1,0,1,1,100,0,55), (12,2,0,1,1,100,42,0),
            (13,3,0,0,0,100,None,None)])
        for kind,wip,expected in [('prospect','any',[1,3,11,13]), ('customer','any',[2,3,12,13]), ('prospect','off',[1,11]), ('customer','off',[2,12])]:
            query,_,_ = reader.portal_selection({'projectFilter':{'statusCodes':['07'],'outOfWip':wip,'relationshipType':kind}})
            self.assertEqual([r[0] for r in db.execute(query)], expected)
        db.close()
        self.assertIsNone(reader.project_filter({'statusCodes':[],'outOfWip':'any','relationshipType':'any'}))
        for kind in ['invalid', True, None, "customer' OR 1=1"]:
            with self.assertRaises(ValueError):
                reader.project_filter({'statusCodes':[],'outOfWip':'any','relationshipType':kind})

    def test_project_filter_rejects_sql_and_ambiguous_flags(self):
        for value in [{'statusCodes':["07'); DELETE"],'outOfWip':'any'}, {'statusCodes':['07','07'],'outOfWip':'off'}, {'statusCodes':[],'outOfWip':True}, {'statusCodes':'07','outOfWip':'any'}]:
            with self.assertRaises(ValueError):reader.project_filter(value)
        self.assertIsNone(reader.project_filter({'statusCodes':[],'outOfWip':'any'}))

if __name__ == '__main__': unittest.main()

