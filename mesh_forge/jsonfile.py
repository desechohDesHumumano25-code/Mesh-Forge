import json,os,tempfile

def write_json(path,data,**options):
    """Write or replace a JSON file. An existing file survives if anything fails."""
    text=json.dumps(data,indent=2,**options)
    fd,temp=tempfile.mkstemp(prefix='.meshforge-',suffix='.tmp',dir=os.path.dirname(os.path.abspath(path)))
    try:
        with os.fdopen(fd,'w',encoding='utf8') as f:f.write(text)
        os.replace(temp,path)
    except BaseException:
        os.unlink(temp)
        raise
