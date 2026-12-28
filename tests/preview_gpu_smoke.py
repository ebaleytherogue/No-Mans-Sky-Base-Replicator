"""Desktop acceptance check: real WebGL 2 shader compilation and rendered pixels.
Run on a Windows desktop with Qt WebEngine and graphics drivers installed.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QTimer
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEngineUrlScheme
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication
from base_preview import render_preview
from preview_window import SCHEME, VIEWER, ViewerContent, ViewerPage, ViewerRequests
from tempfile import TemporaryDirectory
import json


def main():
    scheme = QWebEngineUrlScheme(SCHEME)
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    QWebEngineUrlScheme.registerScheme(scheme)
    app = QApplication(['GPU renderer smoke test'])
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        (folder / 'manifest.json').write_text(json.dumps({'schema': 1, 'parts': {'TEST': 'mesh.json'}}))
        (folder / 'mesh.json').write_text(json.dumps({'vertices': [[-1,-1,0],[1,-1,0],[0,1,0]], 'indices':[0,1,2]}))
        html, _ = render_preview({'Objects': [{'ObjectID':'^TEST', 'Position':[0,0,0], 'Up':[0,1,0], 'At':[0,0,1]}]}, 'GPU smoke', folder)
    profile = QWebEngineProfile(app)
    interceptor = ViewerRequests(profile)
    profile.setUrlRequestInterceptor(interceptor)
    handler = ViewerContent(profile)
    handler.html = html.encode('utf-8')
    profile.installUrlSchemeHandler(SCHEME, handler)
    view = QWebEngineView()
    page = ViewerPage(profile, view)
    view.setPage(page)
    view.resize(1100, 700)
    outcome = {'ok': False}

    def done(result):
        print('Real WebGL check:', result, flush=True)
        try:
            parsed = json.loads(result)
            outcome['ok'] = parsed['opaque'] and parsed['triangles'] == 1
        except (ValueError, TypeError, KeyError):
            pass
        app.quit()

    def loaded(ok):
        if not ok:
            app.quit()
            return
        page.runJavaScript("""(()=>{try{
            $('display').value='shapes';$('renderer').value='gpu';camera.yaw=0;camera.pitch=0;fit();
            const result=gpuFrame(DATA.objects,canvas.clientWidth,canvas.clientHeight,1);
            if(!result)return JSON.stringify({error:gpuFailure||'No GPU result'});
            const pixel=new Uint8Array(4),gl=gpu.gl;
            gl.readPixels(Math.floor(gpuCanvas.width/2),Math.floor(gpuCanvas.height/2),1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
            return JSON.stringify({opaque:pixel[3]===255,rgba:[...pixel],triangles:result.triangles,renderer:gpu.renderer,software:gpu.software});
        }catch(e){return JSON.stringify({error:String(e)})}})()""", done)

    view.loadFinished.connect(loaded)
    view.show()
    view.load(VIEWER)
    QTimer.singleShot(20000, app.quit)
    app.exec()
    view.close()
    assert outcome['ok'], 'WebGL pixel verification did not pass; check GPU/Qt availability.'


if __name__ == '__main__':
    main()
