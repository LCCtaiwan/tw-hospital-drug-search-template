"""Read the same private Drive XLSX file twice by metadata, verifying its content digest."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys

MAX = 8 * 1024**2


def download(session, file_id, output):
    if not re.fullmatch('[a-zA-Z0-9_-]{10,160}',file_id):
        raise ValueError('file ID')
    url = 'https://www.googleapis.com/drive/v3/files/'+file_id
    def get(options):
        response = session.get(url,params={'supportsAllDrives':'true',**options},
                               timeout=60,allow_redirects=False,stream=True)
        if response.status_code != 200:
            raise ValueError('source unavailable')
        return response
    def metadata():
        with get({'fields':'id,version,mimeType,size,sha256Checksum,trashed'}) as response:
            return response.json()
    meta = metadata()
    if (meta['id'] != file_id or meta['trashed'] or not 0 < int(meta['size']) <= MAX
            or meta['mimeType'] != 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'):
        raise ValueError('invalid input')
    raw = bytearray()
    with get({'alt':'media'}) as response:
        for chunk in response.iter_content(65536):
            raw.extend(chunk)
            if len(raw)>MAX:
                raise ValueError('too large')
    if (len(raw)!=int(meta['size']) or hashlib.sha256(raw).hexdigest()!=meta['sha256Checksum']
            or metadata()!=meta):
        raise ValueError('input changed')
    with output.open('xb') as f:
        f.write(raw)


if __name__ == '__main__':
    try:
        from google.oauth2.service_account import Credentials
        from google.auth.transport.requests import AuthorizedSession
        info=json.loads(os.environ['DRIVE_READER_JSON'])
        if (info['type']!='service_account' or info['token_uri']!='https://oauth2.googleapis.com/token'
                or not info['client_email'].endswith('.iam.gserviceaccount.com')):
            raise ValueError('invalid credentials')
        identity=Credentials.from_service_account_info(info,scopes=['https://www.googleapis.com/auth/drive.readonly'])
        with AuthorizedSession(identity) as session:
            download(session,os.environ['DRIVE_XLSX_ID'],Path(sys.argv[1]))
    except Exception as e:
        sys.exit('Drive 讀取失敗，請檢查唯讀權限、檔案與版本。未使用其他來源。'+type(e).__name__)
