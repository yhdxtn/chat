"""Windows WebView2 desktop host: native DirectWrite text and QCE UI."""
import argparse
import ctypes
import json
import os
import sys
import threading
from pathlib import Path
import webview
from core.service import Service
from core.version import SOURCE_URLS
from core.edge_chrome import NativeFrame
from core.paths import app_data_root
from core.window_state import DEFAULT_SIZE,MIN_SIZE,WindowPlacement
from core.windows_shell import reveal_file

BASE=Path(getattr(sys,'_MEIPASS',Path(__file__).parent))
UI=BASE/'ui-qce'


class Api:
    def __init__(self,service):
        self._service=service;self._window=None;self._frame=None
        self._exiting=False;self._smoke=False;self._launched_hidden=False;self._background_close=False
        self._tray=None;self._tray_menu=None;self._tray_handlers=None

    def show_main(self):
        window=self._window
        if window is None:return
        try:
            from System import Action
            from System.Windows.Forms import FormWindowState
            native=window.native
            def show():
                if native.WindowState==FormWindowState.Minimized:native.WindowState=FormWindowState.Normal
                native.Show();native.Activate()
            if native.InvokeRequired:native.Invoke(Action(show))
            else:show()
        except Exception:
            try:window.show()
            except Exception:pass

    def exit_app(self):
        window=self._window
        if window is None:return
        if any(t['status'] in ('running','queued') for t in self._service.config['tasks']):self.show_main()
        self._exiting=True
        try:window.destroy()
        except Exception:self._exiting=False

    def close_window(self):
        window=self._window
        if window is None:return
        if self._background_close and not self._exiting:
            try:window.hide()
            except Exception:pass
        else:window.destroy()

    def _sync_autostart(self,enabled):
        if os.name!='nt' or self._smoke or not isinstance(getattr(self._service,'config',None),dict):return
        from core.autostart import background_command,set_enabled
        service=self._service
        data_dir=service.root.resolve() if service.root.resolve()!=app_data_root().resolve() else None
        command=background_command(Path(__file__).resolve(),data_dir=data_dir) if enabled else ''
        set_enabled(bool(enabled),command)

    def _sync_tray(self):
        tray=self._tray
        if tray is None:return
        visible=bool(self._service.config.get('auto_start_enabled')) or self._launched_hidden
        def sync():
            try:tray.Visible=visible
            except Exception:pass
        try:
            native=getattr(self._window,'native',None)
            if native is not None and native.InvokeRequired:
                from System import Action
                native.Invoke(Action(sync))
            else:sync()
        except Exception:pass

    def _install_tray(self):
        if os.name!='nt':return
        from System import Action
        from System.Windows.Forms import ContextMenuStrip,NotifyIcon,ToolStripMenuItem
        def install():
            if self._tray is not None:return
            try:
                from System.Drawing import Icon,SystemIcons
                icon_file=BASE/'ui-qce/icon.ico'
                tray=NotifyIcon()
                tray.Icon=Icon(str(icon_file)) if icon_file.exists() else SystemIcons.Application
                tray.Text='Moect'
                menu=ContextMenuStrip()
                open_item=ToolStripMenuItem('打开 Moect');exit_item=ToolStripMenuItem('退出')
                def show_main(*_):self.show_main()
                def exit_app(*_):self.exit_app()
                open_item.Click+=show_main;exit_item.Click+=exit_app
                menu.Items.Add(open_item);menu.Items.Add(exit_item)
                tray.ContextMenuStrip=menu;tray.DoubleClick+=show_main
                self._tray=tray;self._tray_menu=menu;self._tray_handlers=(open_item,exit_item,show_main,exit_app)
                self._sync_tray()
            except Exception:
                self._tray=None
        try:
            native=self._window.native
            if native.InvokeRequired:native.Invoke(Action(install))
            else:install()
        except Exception:pass

    def _dispose_tray(self):
        tray=self._tray
        if tray is None:return
        self._tray=None
        try:
            tray.Visible=False;tray.Dispose()
        except Exception:pass

    def _paint_frame(self):
        from System import Action
        from System.Drawing import ColorTranslator
        color=self._service.appearance()['background']
        def paint():
            self._window.native.BackColor=ColorTranslator.FromHtml(color)
        self._window.native.Invoke(Action(paint))

    def invoke(self,action,payload=None):
        try:
            if not isinstance(action,str) or not isinstance(payload or {},dict):raise ValueError('请求无效')
            payload=payload or {}
            bounded = {k: v for k, v in payload.items() if k != 'sessions'} if action == 'export' else payload
            if len(json.dumps(bounded))>100000:raise ValueError('请求过大')
            svc=self._service;window=self._window
            if action.startswith('window_'):
                if action=='window_overlay':
                    if not isinstance(payload.get('active'),bool):raise ValueError('窗口遮罩状态无效')
                    # Compatibility only. The WebView now covers the full client
                    # area, so its overlay paints in one pass without native dimming.
                elif action=='window_resize':
                    edge=payload.get('edge')
                    if edge not in ('n','s','e','w','nw','ne','sw','se'):raise ValueError('窗口边缘无效')
                    from System import Action
                    window.native.Invoke(Action(lambda:self._frame.resize(edge)))
                elif action=='window_drag':
                    from System import Action
                    # ReleaseCapture must run on the HWND's owning UI thread.
                    window.native.Invoke(Action(self._frame.drag))
                elif action=='window_minimize':window.minimize()
                elif action=='window_maximize':
                    window.restore() if self._frame.isMaximized() else window.maximize()
                elif action=='window_close':self.close_window()
                elif action!='window_state':raise ValueError('不支持的窗口操作')
                return {'result':{'maximized':self._frame.isMaximized()}}
            if action in ('choose_archive','choose_output','choose_storage','choose_cache','choose_diagnostics'):
                folders=window.create_file_dialog(webview.FileDialog.FOLDER)
                if not folders:return {'result':{'cancelled':True}}
                if action=='choose_output':
                    result=svc.set_export_directory(folders[0])
                elif action=='choose_archive':result=svc.import_archive(folders[0])
                elif action=='choose_cache':result=svc.storage_job('storage_migrate', folders[0])
                elif action=='choose_diagnostics':
                    from core.diagnostics import write_report
                    result=write_report(svc, folders[0], payload.get('id'))
                else:result=svc.add_storage(folders[0])
            elif action=='open_task_folder':
                reveal_file(svc.task_file(payload.get('id')))
                result={'ok':True}
            elif action in ('open_export','open_output'):
                if action=='open_export':target=svc.task_file(payload.get('id'))
                else:
                    target=Path(svc.config['export_dir']);target.mkdir(parents=True,exist_ok=True)
                os.startfile(str(target));result={'ok':True}
            elif action=='source':
                url=SOURCE_URLS.get(payload.get('name'))
                if url:os.startfile(url)
                result={'ok':True}
            elif action=='online_open_link':
                from core.online_protocol import web_url
                os.startfile(web_url(payload.get('url')));result={'ok':True}
            elif action=='update_apply':
                result=svc.online.prepare_apply()
                self._exiting=True
                window.destroy()
            elif action=='one_click_setup':
                if os.name!='nt':raise ValueError('一键配置目前仅支持 Windows。')
                from core.codex_setup import configure_codex
                codex=configure_codex()
                svc.settings({'auto_start_enabled':True,'auto_refresh_enabled':True})
                try:self._sync_autostart(True)
                except OSError:raise ValueError('开机自启设置未能写入系统，请检查权限后重试。') from None
                self._background_close=True
                self._sync_tray()
                result={'ok':True,'codex':codex,'autostart':True,'config':str(svc.config_path)}
            else:
                if action=='settings' and 'auto_start_enabled' in payload:
                    if type(payload['auto_start_enabled']) is not bool:raise ValueError('开机自启选项无效')
                    try:self._sync_autostart(payload['auto_start_enabled'])
                    except OSError:raise ValueError('开机自启设置未能写入系统，请检查权限后重试。') from None
                result=svc.call(action,payload)
                if action=='settings':
                    self._background_close=bool(svc.config.get('auto_start_enabled')) and not self._smoke
                    self._sync_tray()
                    self._paint_frame()
            return {'result':result}
        except Exception as exc:return {'error':str(exc)[:240] or '操作失败'}

    def _install_frame(self):
        from System import Action
        from System.Drawing import Icon,ColorTranslator
        from System.Windows.Forms import Padding
        def install():
            form=self._window.native
            form.BackColor=ColorTranslator.FromHtml(self._service.appearance()['background'])
            self._frame=NativeFrame(form.Handle.ToInt64())
            self._frame.hideBorder()
            self._placement=WindowPlacement(form,self._service,self._frame)
            # Fill every client pixel. User-driven edge input is forwarded to
            # Windows' native sizing loop, preserving snap, DPI and min sizes.
            form.Padding=Padding(0)
            def resize(*_):
                if not form.webview.IsDisposed and form.webview.CoreWebView2 is not None:
                    state=json.dumps({'maximized':self._frame.isMaximized()})
                    form.webview.CoreWebView2.ExecuteScriptAsync('window.dispatchEvent(new CustomEvent("wce-window-state",{detail:'+state+'}));')
            self._resize_handler=resize
            form.Resize+=resize
            form.DpiChanged+=resize
            resize()
            def browser_ready(*_):
                core=form.webview.CoreWebView2
                if core is None:return
                try:
                    core.Settings.IsNonClientRegionSupportEnabled=True
                    script='window.__wceNativeRegions=true;'
                except Exception:
                    # The UI-thread bridge above remains the fallback for old
                    # WebView2 SDKs; modern runtimes use native CSS hit testing.
                    script='window.__wceNativeRegions=false;'
                core.AddScriptToExecuteOnDocumentCreatedAsync(script)
                core.ExecuteScriptAsync(script)
                if core.Source and core.Source.startswith('file:'):core.Reload()
            self._browser_ready_handler=browser_ready
            form.webview.CoreWebView2InitializationCompleted+=browser_ready
            if form.webview.CoreWebView2 is not None:browser_ready()
            icon=BASE/'ui-qce/icon.ico'
            if icon.exists():form.Icon=Icon(str(icon))
            self._install_tray()
        self._window.native.Invoke(Action(install))


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--demo',action='store_true')
    parser.add_argument('--hidden',action='store_true')
    parser.add_argument('--data-dir');parser.add_argument('--smoke');parser.add_argument('--self-check')
    args=parser.parse_args()
    if args.self_check:
        from core.selfcheck import run
        return run(args.self_check)
    instance=None
    if os.name=='nt':
        from core.instance import SingleInstance
        instance=SingleInstance(args.data_dir or app_data_root())
        if instance.already_running:
            if not args.hidden:instance.signal_show()
            instance.close()
            return 0
    # Select monitor-native physical pixels before creating any HWND.
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        service=Service(BASE/'ui',args.data_dir)
    except OSError as exc:
        if instance:instance.close()
        ctypes.windll.user32.MessageBoxW(None,str(exc),'Moect 启动失败',0x10)
        return 1
    if args.demo:service.demo()
    hidden=bool(args.hidden) and getattr(service,'_startup_reconnect_allowed',False)
    if isinstance(getattr(service,'config',None),dict):
        try:service.auto_refresh.set_enabled(bool(service.config.get('auto_refresh_enabled',True)))
        except Exception:pass
        if os.name=='nt' and not args.smoke:
            from core.autostart import background_command,set_enabled
            try:
                enabled=bool(service.config.get('auto_start_enabled'))
                data_dir=service.root.resolve() if service.root.resolve()!=app_data_root().resolve() else None
                set_enabled(enabled,background_command(Path(__file__).resolve(),data_dir=data_dir) if enabled else '')
            except OSError:pass
    api=Api(service)
    api._smoke=bool(args.smoke);api._launched_hidden=hidden
    api._background_close=bool(service.config.get('auto_start_enabled')) and not args.smoke
    window=webview.create_window('Moect · 聊天记录归档',(UI/'index.html').as_uri(),
        js_api=api,width=DEFAULT_SIZE[0],height=DEFAULT_SIZE[1],min_size=MIN_SIZE,frameless=True,
        easy_drag=False,shadow=True,hidden=hidden,background_color=service.appearance()['background'])
    api._window=window
    window.events.before_show+=api._install_frame
    def closing():
        if api._background_close and not api._exiting:
            try:window.hide()
            except Exception:pass
            return False
        if any(t['status'] in ('running','queued') for t in service.config['tasks']):
            if not window.create_confirmation_dialog('退出软件','仍有任务正在处理，退出会取消任务。是否退出？'):
                api._exiting=False
                return False
        api._dispose_tray()
        return True
    window.events.closing+=closing
    def closed():
        api._exiting=True
        api._dispose_tray()
        try:service.shutdown()
        finally:
            if instance:instance.close()
    window.events.closed+=closed
    def launch():
        if instance is not None:
            def watch():
                while True:
                    try:
                        if instance.wait_show(0.25):api.show_main()
                    except Exception:return
            threading.Thread(target=watch,name='moect-show-window',daemon=True).start()
        if args.smoke:
            if not window.events._pywebviewready.wait(30):return
            from tests.edge_smoke import run
            run(window,api,Path(args.smoke))
    try:
        webview.start(launch,gui='edgechromium',private_mode=True,http_server=False,
                      storage_path=str(service.root/'webview2'))
    except RuntimeError as error:
        if not str(error).startswith('Failed to resolve Python.Runtime.Loader.Initialize from '):
            raise
        ctypes.windll.user32.MessageBoxW(None,
            '无法加载 Moect 的界面组件 Python.Runtime.dll。\n\n'
            '如果使用便携版，请右键官方下载的 ZIP，打开「属性」。如果有「解除锁定」，勾选并应用后，'
            '再完整解压到一个新文件夹。也可以试试安装版。\n\n'
            '如果仍无法启动，请检查 _internal\\pythonnet\\runtime\\Python.Runtime.dll 是否存在，'
            '并在反馈时附上 Windows 版本和安装版或便携版。',
            'Moect 启动失败', 0x10)
        return 1
    finally:
        api._dispose_tray()
        try:service.shutdown()
        finally:
            if instance:instance.close()
    return 0


if __name__=='__main__':sys.exit(main())
