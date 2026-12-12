a = Analysis(['app.py'], datas=[('ui', 'ui')], hiddenimports=['webview.platforms.cocoa'],
             excludes=['tkinter','playwright','pytest','numpy','PyQt6','PySide6'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Mediateka',
          console=False, icon='assets/app.icns', argv_emulation=False)
coll = COLLECT(exe, a.binaries, a.datas, name='Mediateka')
app = BUNDLE(coll, name='Медиатека.app', icon='assets/app.icns',
    bundle_identifier='local.mediateka.music',
    info_plist={
        'CFBundleDisplayName':'Медиатека',
        'CFBundleShortVersionString':'1.0.0',
        'NSAppleEventsUsageDescription':'Сверка и исправление порядка треков в Apple Music.',
        'NSMusicUsageDescription':'Чтение метаданных и импорт выбранных треков.',
        'CFBundleDevelopmentRegion':'ru',
        'LSApplicationCategoryType':'public.app-category.music',
    })
