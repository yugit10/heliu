"""Immutable outputs with independent version selection. Word export is native OOXML."""
from io import BytesIO
from zipfile import ZipFile,ZIP_DEFLATED
from xml.sax.saxutils import escape
import re
from flask import jsonify,send_file


def version(s,idx):
    if type(idx) is not int or not -1<=idx<len(s.get("extras",[])):
        raise ValueError("版本不存在")
    if idx==-1:return s["output"]
    x=s["extras"][idx]
    if x["status"]!="done" or x["kind"]!="revision":
        raise ValueError("只可采用成功的重跑版本")
    return x["output"]


def docx(text):
    body=[]
    for line in text.splitlines():
        line=re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]","",line)
        head=re.match(r"^#{1,6} +",line)
        style='<w:b/><w:sz w:val="32"/>' if head else '<w:sz w:val="22"/>'
        if head:line=line[head.end():]
        body.append('<w:p><w:r><w:rPr><w:rFonts w:eastAsia="Microsoft YaHei"/>'+style+
                    '</w:rPr><w:t xml:space="preserve">'+escape(line)+'</w:t></w:r></w:p>')
    stream=BytesIO()
    with ZipFile(stream,"w",ZIP_DEFLATED) as f:
        f.writestr("[Content_Types].xml",'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        f.writestr("_rels/.rels",'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        f.writestr("word/document.xml",'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'+
                   ''.join(body)+'</w:body></w:document>')
    stream.seek(0)
    return stream


def register(app,engine,payload):
    @app.post("/api/steps/<rid>/<key>/adopt")
    def adopt(rid,key):
        idx=payload().get("index")
        with engine.lock:
            run=engine.get(rid)
            if run["status"]!="done":raise ValueError("请等待任务完成")
            step=run["steps"][key]
            version(step,idx)
            step["adopted"]=idx
            engine.save(run)
            return jsonify(run)

    @app.get("/api/word/<rid>/<key>/<int:number>")
    def word(rid,key,number):
        s=engine.get(rid)["steps"][key]
        return send_file(docx(version(s,number-1)),as_attachment=True,download_name="Heliu-"+key+".docx",
            mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
