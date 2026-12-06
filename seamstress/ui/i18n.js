// Seamstress 界面文字：中文 / English / Español / 日本語 / 한국어
const LANGS = {zh: '中文', en: 'English', es: 'Español', ja: '日本語', ko: '한국어'};

const I18N = {
zh: {
  app_sub: '英雄联盟 · 关键时刻配乐', chip_client: '客户端', chip_game: '对局',
  now_playing: '正在播放', stop: '停止',
  grp_client: '客户端', grp_rift: '峡谷', grp_fight: '团战时刻', grp_result: '对局结算',
  playing: '播放中', waiting_cut: '等待切换点…', disabled: '已关闭', local: '本地', local_hint: '优先播放音乐文件夹里的歌',
  none_set: '未设置 · 点卡片选歌', preview: '▶ 试听', click_to_pick: '点击卡片选歌',
  kind_song: '单曲', kind_playlist: '歌单', kind_preset: '预设', kind_synced: '网易云同步', kind_custom: '自建',
  drawer_title: '选择音乐', drawer_for: '为 {x} 选音乐', close: '关闭',
  tab_playlists: '歌单', tab_library: '歌曲库', tab_add: '添加歌曲',
  in_use: '使用中', use_this: '使用', refresh: '刷新', edit: '编辑', delete: '删除', songs_n: '{n} 首',
  used_by: '用于：{x}', new_playlist: '+ 新建歌单', sync_playlist: '同步网易云歌单',
  sync_ph: '粘贴网易云歌单链接或 ID', sync: '同步', syncing: '同步中…', synced_ok: '已同步「{x}」，共 {n} 首',
  not_synced: '还没同步，播放时直接放整个歌单',
  search_song: '歌曲', search_playlist: '歌单', search_ph: '输入歌名或歌手', search: '搜索', searching: '搜索中…',
  no_result: '没有找到结果，换个关键词试试', search_hint: '搜索网易云：点“加入”放进歌曲库，点“使用”直接设为当前场景。',
  paste_ph: '或粘贴网易云歌曲 / 歌单链接', add: '加入', added: '已加入歌曲库：{x}', set_ok: '已为【{s}】设置：{x}',
  lib_empty: '歌曲库是空的。去“添加歌曲”里搜索或粘贴链接。', lib_hint: '点一首歌设为单曲；勾选几首可以建成歌单。',
  selected_n: '已选 {n} 首', create_from_sel: '用选中的歌新建歌单', add_to_pl: '加入歌单…', clear_sel: '取消选择',
  pl_name_ph: '歌单名称', save: '保存', cancel: '取消', confirm_delete: '确定删除「{x}」吗？', remove_from_pl: '移出',
  pl_saved: '歌单已保存', from_playlist: '来自歌单',
  log: '日志', diag: '诊断', music_folder: '音乐文件夹', settings: '设置', quit: '退出', quit_confirm: '退出 Seamstress？',
  reset_presets: '恢复赛事预设', reset_confirm: '把所有场景恢复成赛事预设曲目？（歌曲库和自建歌单会保留）', reset_done: '已恢复赛事预设',
  diag_title: '诊断信息', copy: '复制', copied: '已复制', recheck: '重新检查', checking: '检查中…',
  set_title: '设置', sec_general: '常规', sec_player: '播放器', sec_rules: '切歌规则', sec_sound: '声音', sec_scenes: '场景',
  sec_update: '更新', sec_adv: '高级',
  language: '语言', player: '使用的播放器', player_note_netease: '可以给每个场景指定具体的歌和歌单。',
  player_note_other: '这个播放器只能由 Seamstress 控制播放 / 暂停和音量，放的是它当前的播放队列；给场景指定歌曲需要网易云音乐。',
  test_play: '试播', testing: '正在打开播放器并试播…',
  min_play: '每首歌至少播放', event_delay: '事件后最多等待切换点', phase_wait: '阶段变化最多等待', sec_unit: '秒',
  beat_sync: '在音乐的小节开头 / 停顿处切换', fade_out: '切入音乐时游戏音量淡出', fade_in: '音乐结束后游戏音量恢复',
  ms_unit: '毫秒', music_vol: '本地音乐音量', mute_game: '运行时关闭游戏自带的背景音乐（技能音效保留）',
  scene_enabled: '启用', team: '触发条件', team_any: '任何一方', team_ally: '我方', team_enemy: '敌方', team_self: '我自己',
  team_involved: '我击杀或助攻', game_vol: '播放时游戏音量',
  auto_update: '启动时自动检查更新', check_now: '立即检查', up_to_date: '已经是最新版本（{v}）',
  update_available: '发现新版本 {v}', update_btn: '下载并安装', later: '以后再说', updating: '正在下载更新…',
  update_failed: '更新失败：{x}', current_version: '当前版本 {v}',
  league_path: '英雄联盟客户端文件夹', open_config: '打开配置文件', saved: '设置已保存',
  wz_welcome: '欢迎使用 Seamstress', wz_lang: '请选择界面语言', wz_player: '你用哪个播放器听歌？',
  wz_player_hint: '选好后点“试播”，Seamstress 会打开它并放一首歌，确认能听到声音就完成了。',
  wz_heard: '听到了，就用它', wz_not_heard: '没听到', wz_done: '设置完成！打开英雄联盟客户端，音乐就会自动跟上。',
  next: '下一步', back: '上一步', finish: '开始使用', skip: '跳过',
  test_ok: '{p} 已经在播放了。听到声音了吗？', test_running: '{p} 已打开，但没检测到声音。如果你听到了音乐，也可以直接确认。',
  test_fail: '没能打开 {p}。请先确认已安装并登录，必要时手动打开它，再试一次。',
},
en: {
  app_sub: 'League of Legends · Key-moment soundtrack', chip_client: 'Client', chip_game: 'Match',
  now_playing: 'Now playing', stop: 'Stop',
  grp_client: 'Client', grp_rift: 'The Rift', grp_fight: 'Teamfights', grp_result: 'Game end',
  playing: 'Playing', waiting_cut: 'Waiting for a cut point…', disabled: 'Off', local: 'Local', local_hint: 'Plays songs from your music folder first',
  none_set: 'Not set · click the card to pick music', preview: '▶ Preview', click_to_pick: 'Click a card to pick music',
  kind_song: 'Song', kind_playlist: 'Playlist', kind_preset: 'Preset', kind_synced: 'NetEase sync', kind_custom: 'Custom',
  drawer_title: 'Pick music', drawer_for: 'Music for {x}', close: 'Close',
  tab_playlists: 'Playlists', tab_library: 'Library', tab_add: 'Add songs',
  in_use: 'In use', use_this: 'Use', refresh: 'Refresh', edit: 'Edit', delete: 'Delete', songs_n: '{n} songs',
  used_by: 'Used by: {x}', new_playlist: '+ New playlist', sync_playlist: 'Sync a NetEase playlist',
  sync_ph: 'Paste a NetEase playlist link or ID', sync: 'Sync', syncing: 'Syncing…', synced_ok: 'Synced "{x}" ({n} songs)',
  not_synced: 'Not synced yet; the whole playlist will play',
  search_song: 'Songs', search_playlist: 'Playlists', search_ph: 'Song title or artist', search: 'Search', searching: 'Searching…',
  no_result: 'No results. Try other keywords.', search_hint: 'Search NetEase: "Add" puts a song in your library, "Use" sets it for this scene.',
  paste_ph: 'Or paste a NetEase song / playlist link', add: 'Add', added: 'Added to library: {x}', set_ok: '[{s}] now uses: {x}',
  lib_empty: 'Your library is empty. Search or paste a link under "Add songs".', lib_hint: 'Click a song to use it alone; tick several to build a playlist.',
  selected_n: '{n} selected', create_from_sel: 'New playlist from selection', add_to_pl: 'Add to playlist…', clear_sel: 'Clear',
  pl_name_ph: 'Playlist name', save: 'Save', cancel: 'Cancel', confirm_delete: 'Delete "{x}"?', remove_from_pl: 'Remove',
  pl_saved: 'Playlist saved', from_playlist: 'From playlist',
  log: 'Log', diag: 'Diagnostics', music_folder: 'Music folder', settings: 'Settings', quit: 'Quit', quit_confirm: 'Quit Seamstress?',
  reset_presets: 'Restore presets', reset_confirm: 'Restore every scene to the esports presets? (Your library and playlists are kept.)', reset_done: 'Presets restored',
  diag_title: 'Diagnostics', copy: 'Copy', copied: 'Copied', recheck: 'Check again', checking: 'Checking…',
  set_title: 'Settings', sec_general: 'General', sec_player: 'Player', sec_rules: 'Switching rules', sec_sound: 'Sound', sec_scenes: 'Scenes',
  sec_update: 'Updates', sec_adv: 'Advanced',
  language: 'Language', player: 'Music player', player_note_netease: 'You can pick specific songs and playlists for every scene.',
  player_note_other: 'Seamstress can only play / pause this player and control its volume; it plays whatever is in its queue. Picking songs per scene needs NetEase Cloud Music.',
  test_play: 'Test', testing: 'Opening the player and playing a song…',
  min_play: 'Play each song for at least', event_delay: 'After an event, wait for a cut point up to', phase_wait: 'On phase change, wait up to', sec_unit: 's',
  beat_sync: 'Switch on a bar start or a pause in the music', fade_out: 'Game volume fade-out', fade_in: 'Game volume fade-in after music',
  ms_unit: 'ms', music_vol: 'Local music volume', mute_game: "Turn off the game's own background music while running (effects stay)",
  scene_enabled: 'On', team: 'Trigger', team_any: 'Either team', team_ally: 'My team', team_enemy: 'Enemy team', team_self: 'Me',
  team_involved: 'My kill or assist', game_vol: 'Game volume while playing',
  auto_update: 'Check for updates on startup', check_now: 'Check now', up_to_date: "You're up to date ({v})",
  update_available: 'Version {v} is available', update_btn: 'Download & install', later: 'Later', updating: 'Downloading update…',
  update_failed: 'Update failed: {x}', current_version: 'Current version {v}',
  league_path: 'League client folder', open_config: 'Open config file', saved: 'Settings saved',
  wz_welcome: 'Welcome to Seamstress', wz_lang: 'Choose your language', wz_player: 'Which player do you listen with?',
  wz_player_hint: 'Pick one and press "Test". Seamstress will open it and play a song; confirm you can hear it.',
  wz_heard: 'I hear it, use this', wz_not_heard: "I can't hear it", wz_done: "All set! Open the League client and the music will follow.",
  next: 'Next', back: 'Back', finish: 'Start', skip: 'Skip',
  test_ok: '{p} is playing. Can you hear it?', test_running: "{p} is open but no sound was detected. If you hear music, you can still confirm.",
  test_fail: "Couldn't open {p}. Make sure it's installed and signed in, open it manually if needed, and try again.",
},
es: {
  app_sub: 'League of Legends · Música para los momentos clave', chip_client: 'Cliente', chip_game: 'Partida',
  now_playing: 'Reproduciendo', stop: 'Detener',
  grp_client: 'Cliente', grp_rift: 'La Grieta', grp_fight: 'Peleas de equipo', grp_result: 'Fin de partida',
  playing: 'Sonando', waiting_cut: 'Esperando un punto de corte…', disabled: 'Desactivado', local: 'Local', local_hint: 'Usa primero las canciones de tu carpeta de música',
  none_set: 'Sin música · haz clic en la tarjeta', preview: '▶ Escuchar', click_to_pick: 'Haz clic en una tarjeta para elegir música',
  kind_song: 'Canción', kind_playlist: 'Lista', kind_preset: 'Predefinida', kind_synced: 'Sincronizada', kind_custom: 'Propia',
  drawer_title: 'Elegir música', drawer_for: 'Música para {x}', close: 'Cerrar',
  tab_playlists: 'Listas', tab_library: 'Biblioteca', tab_add: 'Añadir',
  in_use: 'En uso', use_this: 'Usar', refresh: 'Actualizar', edit: 'Editar', delete: 'Eliminar', songs_n: '{n} canciones',
  used_by: 'Se usa en: {x}', new_playlist: '+ Nueva lista', sync_playlist: 'Sincronizar una lista de NetEase',
  sync_ph: 'Pega el enlace o ID de una lista de NetEase', sync: 'Sincronizar', syncing: 'Sincronizando…', synced_ok: '«{x}» sincronizada ({n} canciones)',
  not_synced: 'Aún sin sincronizar; se reproducirá la lista entera',
  search_song: 'Canciones', search_playlist: 'Listas', search_ph: 'Título o artista', search: 'Buscar', searching: 'Buscando…',
  no_result: 'Sin resultados. Prueba con otras palabras.', search_hint: 'Busca en NetEase: «Añadir» la guarda en tu biblioteca, «Usar» la asigna a esta escena.',
  paste_ph: 'O pega un enlace de canción / lista de NetEase', add: 'Añadir', added: 'Añadida a la biblioteca: {x}', set_ok: '[{s}] ahora usa: {x}',
  lib_empty: 'Tu biblioteca está vacía. Busca o pega un enlace en «Añadir».', lib_hint: 'Haz clic en una canción para usarla sola; marca varias para crear una lista.',
  selected_n: '{n} seleccionadas', create_from_sel: 'Nueva lista con la selección', add_to_pl: 'Añadir a una lista…', clear_sel: 'Quitar selección',
  pl_name_ph: 'Nombre de la lista', save: 'Guardar', cancel: 'Cancelar', confirm_delete: '¿Eliminar «{x}»?', remove_from_pl: 'Quitar',
  pl_saved: 'Lista guardada', from_playlist: 'De la lista',
  log: 'Registro', diag: 'Diagnóstico', music_folder: 'Carpeta de música', settings: 'Ajustes', quit: 'Salir', quit_confirm: '¿Salir de Seamstress?',
  reset_presets: 'Restaurar predefinidas', reset_confirm: '¿Restaurar todas las escenas a las canciones predefinidas? (Se conservan tu biblioteca y tus listas.)', reset_done: 'Predefinidas restauradas',
  diag_title: 'Diagnóstico', copy: 'Copiar', copied: 'Copiado', recheck: 'Volver a comprobar', checking: 'Comprobando…',
  set_title: 'Ajustes', sec_general: 'General', sec_player: 'Reproductor', sec_rules: 'Reglas de cambio', sec_sound: 'Sonido', sec_scenes: 'Escenas',
  sec_update: 'Actualizaciones', sec_adv: 'Avanzado',
  language: 'Idioma', player: 'Reproductor de música', player_note_netease: 'Puedes elegir canciones y listas concretas para cada escena.',
  player_note_other: 'Seamstress solo puede reproducir / pausar este reproductor y ajustar su volumen; suena lo que tenga en cola. Para elegir canciones por escena hace falta NetEase Cloud Music.',
  test_play: 'Probar', testing: 'Abriendo el reproductor y probando…',
  min_play: 'Reproducir cada canción al menos', event_delay: 'Tras un evento, esperar un punto de corte hasta', phase_wait: 'Al cambiar de fase, esperar hasta', sec_unit: 's',
  beat_sync: 'Cambiar al inicio de un compás o en una pausa', fade_out: 'Fundido de salida del juego', fade_in: 'Recuperación del volumen del juego',
  ms_unit: 'ms', music_vol: 'Volumen de música local', mute_game: 'Apagar la música de fondo del juego mientras se ejecuta (los efectos se mantienen)',
  scene_enabled: 'Activa', team: 'Se activa con', team_any: 'Cualquier equipo', team_ally: 'Mi equipo', team_enemy: 'Equipo enemigo', team_self: 'Yo',
  team_involved: 'Mi asesinato o asistencia', game_vol: 'Volumen del juego al sonar',
  auto_update: 'Buscar actualizaciones al iniciar', check_now: 'Buscar ahora', up_to_date: 'Tienes la última versión ({v})',
  update_available: 'Versión {v} disponible', update_btn: 'Descargar e instalar', later: 'Más tarde', updating: 'Descargando actualización…',
  update_failed: 'Error al actualizar: {x}', current_version: 'Versión actual {v}',
  league_path: 'Carpeta del cliente de League', open_config: 'Abrir archivo de configuración', saved: 'Ajustes guardados',
  wz_welcome: 'Bienvenido a Seamstress', wz_lang: 'Elige tu idioma', wz_player: '¿Con qué reproductor escuchas música?',
  wz_player_hint: 'Elige uno y pulsa «Probar». Seamstress lo abrirá y pondrá una canción; confirma que la oyes.',
  wz_heard: 'La oigo, usar este', wz_not_heard: 'No la oigo', wz_done: '¡Listo! Abre el cliente de League y la música te seguirá.',
  next: 'Siguiente', back: 'Atrás', finish: 'Empezar', skip: 'Omitir',
  test_ok: '{p} está sonando. ¿Lo oyes?', test_running: '{p} está abierto pero no se detectó sonido. Si oyes música, puedes confirmar igualmente.',
  test_fail: 'No se pudo abrir {p}. Comprueba que está instalado y con sesión iniciada, ábrelo a mano si hace falta y vuelve a probar.',
},
ja: {
  app_sub: 'リーグ・オブ・レジェンド · 名場面BGM', chip_client: 'クライアント', chip_game: '試合',
  now_playing: '再生中', stop: '停止',
  grp_client: 'クライアント', grp_rift: 'リフト', grp_fight: '集団戦', grp_result: '試合結果',
  playing: '再生中', waiting_cut: '切り替えポイント待ち…', disabled: 'オフ', local: 'ローカル', local_hint: '音楽フォルダの曲を優先して再生',
  none_set: '未設定 · カードをクリックして選曲', preview: '▶ 試聴', click_to_pick: 'カードをクリックして選曲',
  kind_song: '曲', kind_playlist: 'プレイリスト', kind_preset: 'プリセット', kind_synced: 'NetEase同期', kind_custom: 'マイリスト',
  drawer_title: '選曲', drawer_for: '{x} の音楽', close: '閉じる',
  tab_playlists: 'プレイリスト', tab_library: 'ライブラリ', tab_add: '曲を追加',
  in_use: '使用中', use_this: '使う', refresh: '更新', edit: '編集', delete: '削除', songs_n: '{n} 曲',
  used_by: '使用中のシーン：{x}', new_playlist: '+ 新しいプレイリスト', sync_playlist: 'NetEaseのプレイリストを同期',
  sync_ph: 'NetEaseのプレイリストのリンクかIDを貼り付け', sync: '同期', syncing: '同期中…', synced_ok: '「{x}」を同期しました（{n} 曲）',
  not_synced: 'まだ同期していません。プレイリスト全体を再生します',
  search_song: '曲', search_playlist: 'プレイリスト', search_ph: '曲名またはアーティスト', search: '検索', searching: '検索中…',
  no_result: '見つかりませんでした。別のキーワードを試してください。', search_hint: 'NetEaseを検索：「追加」でライブラリへ、「使う」でこのシーンに設定。',
  paste_ph: 'またはNetEaseの曲 / プレイリストのリンクを貼り付け', add: '追加', added: 'ライブラリに追加：{x}', set_ok: '【{s}】に設定：{x}',
  lib_empty: 'ライブラリは空です。「曲を追加」で検索するかリンクを貼り付けてください。', lib_hint: '曲をクリックで単曲として使用。複数チェックでプレイリストを作成。',
  selected_n: '{n} 曲を選択中', create_from_sel: '選択した曲でプレイリストを作成', add_to_pl: 'プレイリストに追加…', clear_sel: '選択解除',
  pl_name_ph: 'プレイリスト名', save: '保存', cancel: 'キャンセル', confirm_delete: '「{x}」を削除しますか？', remove_from_pl: '外す',
  pl_saved: 'プレイリストを保存しました', from_playlist: 'プレイリストから',
  log: 'ログ', diag: '診断', music_folder: '音楽フォルダ', settings: '設定', quit: '終了', quit_confirm: 'Seamstress を終了しますか？',
  reset_presets: 'プリセットに戻す', reset_confirm: 'すべてのシーンを大会プリセットに戻しますか？（ライブラリとマイリストは残ります）', reset_done: 'プリセットに戻しました',
  diag_title: '診断情報', copy: 'コピー', copied: 'コピーしました', recheck: '再チェック', checking: 'チェック中…',
  set_title: '設定', sec_general: '一般', sec_player: 'プレイヤー', sec_rules: '切り替えルール', sec_sound: 'サウンド', sec_scenes: 'シーン',
  sec_update: 'アップデート', sec_adv: '詳細',
  language: '言語', player: '使う音楽プレイヤー', player_note_netease: 'シーンごとに曲やプレイリストを指定できます。',
  player_note_other: 'このプレイヤーは再生 / 一時停止と音量だけ操作でき、今のキューを再生します。シーンごとの選曲には NetEase Cloud Music が必要です。',
  test_play: 'テスト再生', testing: 'プレイヤーを開いてテスト再生中…',
  min_play: '1曲の最低再生時間', event_delay: 'イベント後に切り替えポイントを待つ最大時間', phase_wait: 'フェーズ変更時の最大待機', sec_unit: '秒',
  beat_sync: '小節の頭や曲の切れ目で切り替える', fade_out: 'ゲーム音のフェードアウト', fade_in: '音楽終了後のゲーム音の復帰',
  ms_unit: 'ミリ秒', music_vol: 'ローカル音楽の音量', mute_game: '起動中はゲーム本来のBGMをオフにする（効果音は残る）',
  scene_enabled: '有効', team: '発動条件', team_any: 'どちらのチームでも', team_ally: '味方', team_enemy: '敵', team_self: '自分',
  team_involved: '自分のキルかアシスト', game_vol: '再生中のゲーム音量',
  auto_update: '起動時にアップデートを確認', check_now: '今すぐ確認', up_to_date: '最新バージョンです（{v}）',
  update_available: '新しいバージョン {v} があります', update_btn: 'ダウンロードしてインストール', later: 'あとで', updating: 'アップデートをダウンロード中…',
  update_failed: 'アップデートに失敗しました：{x}', current_version: '現在のバージョン {v}',
  league_path: 'LoL クライアントのフォルダ', open_config: '設定ファイルを開く', saved: '設定を保存しました',
  wz_welcome: 'Seamstress へようこそ', wz_lang: '言語を選んでください', wz_player: 'どのプレイヤーで音楽を聴きますか？',
  wz_player_hint: '選んで「テスト再生」を押すと、Seamstress がプレイヤーを開いて曲を流します。音が聞こえたら完了です。',
  wz_heard: '聞こえた、これを使う', wz_not_heard: '聞こえない', wz_done: '準備完了！LoL クライアントを開けば音楽が自動で切り替わります。',
  next: '次へ', back: '戻る', finish: '始める', skip: 'スキップ',
  test_ok: '{p} が再生中です。聞こえますか？', test_running: '{p} は開きましたが音が検出されませんでした。音楽が聞こえていればそのまま確定できます。',
  test_fail: '{p} を開けませんでした。インストールとログインを確認し、必要なら手動で開いてからもう一度試してください。',
},
ko: {
  app_sub: '리그 오브 레전드 · 결정적 순간의 BGM', chip_client: '클라이언트', chip_game: '게임',
  now_playing: '재생 중', stop: '정지',
  grp_client: '클라이언트', grp_rift: '협곡', grp_fight: '한타', grp_result: '게임 결과',
  playing: '재생 중', waiting_cut: '전환 지점 기다리는 중…', disabled: '꺼짐', local: '로컬', local_hint: '음악 폴더의 곡을 먼저 재생',
  none_set: '미설정 · 카드를 눌러 음악 선택', preview: '▶ 미리 듣기', click_to_pick: '카드를 눌러 음악 선택',
  kind_song: '곡', kind_playlist: '플레이리스트', kind_preset: '기본', kind_synced: 'NetEase 동기화', kind_custom: '내 목록',
  drawer_title: '음악 선택', drawer_for: '{x}의 음악', close: '닫기',
  tab_playlists: '플레이리스트', tab_library: '라이브러리', tab_add: '곡 추가',
  in_use: '사용 중', use_this: '사용', refresh: '새로고침', edit: '편집', delete: '삭제', songs_n: '{n}곡',
  used_by: '사용하는 장면: {x}', new_playlist: '+ 새 플레이리스트', sync_playlist: 'NetEase 플레이리스트 동기화',
  sync_ph: 'NetEase 플레이리스트 링크나 ID 붙여넣기', sync: '동기화', syncing: '동기화 중…', synced_ok: '"{x}" 동기화 완료 ({n}곡)',
  not_synced: '아직 동기화하지 않았습니다. 플레이리스트 전체를 재생합니다',
  search_song: '곡', search_playlist: '플레이리스트', search_ph: '곡 제목 또는 아티스트', search: '검색', searching: '검색 중…',
  no_result: '결과가 없습니다. 다른 검색어를 입력해 보세요.', search_hint: 'NetEase 검색: "추가"는 라이브러리에 담고, "사용"은 이 장면에 바로 설정합니다.',
  paste_ph: '또는 NetEase 곡 / 플레이리스트 링크 붙여넣기', add: '추가', added: '라이브러리에 추가: {x}', set_ok: '[{s}] 설정: {x}',
  lib_empty: '라이브러리가 비어 있습니다. "곡 추가"에서 검색하거나 링크를 붙여넣으세요.', lib_hint: '곡을 누르면 단일 곡으로 사용, 여러 곡을 체크하면 플레이리스트를 만듭니다.',
  selected_n: '{n}곡 선택됨', create_from_sel: '선택한 곡으로 새 플레이리스트', add_to_pl: '플레이리스트에 추가…', clear_sel: '선택 해제',
  pl_name_ph: '플레이리스트 이름', save: '저장', cancel: '취소', confirm_delete: '"{x}"을(를) 삭제할까요?', remove_from_pl: '빼기',
  pl_saved: '플레이리스트를 저장했습니다', from_playlist: '플레이리스트에서',
  log: '로그', diag: '진단', music_folder: '음악 폴더', settings: '설정', quit: '종료', quit_confirm: 'Seamstress를 종료할까요?',
  reset_presets: '기본값 복원', reset_confirm: '모든 장면을 대회 기본 곡으로 되돌릴까요? (라이브러리와 내 목록은 유지됩니다)', reset_done: '기본값으로 복원했습니다',
  diag_title: '진단 정보', copy: '복사', copied: '복사됨', recheck: '다시 확인', checking: '확인 중…',
  set_title: '설정', sec_general: '일반', sec_player: '플레이어', sec_rules: '전환 규칙', sec_sound: '사운드', sec_scenes: '장면',
  sec_update: '업데이트', sec_adv: '고급',
  language: '언어', player: '사용할 음악 플레이어', player_note_netease: '장면마다 원하는 곡과 플레이리스트를 지정할 수 있습니다.',
  player_note_other: '이 플레이어는 재생 / 일시정지와 볼륨만 제어하며 현재 대기열을 재생합니다. 장면별 곡 지정은 NetEase Cloud Music이 필요합니다.',
  test_play: '테스트 재생', testing: '플레이어를 열고 테스트 재생 중…',
  min_play: '곡당 최소 재생 시간', event_delay: '이벤트 후 전환 지점 최대 대기', phase_wait: '단계 변경 시 최대 대기', sec_unit: '초',
  beat_sync: '마디 시작이나 쉬는 부분에서 전환', fade_out: '게임 소리 페이드 아웃', fade_in: '음악 종료 후 게임 소리 복구',
  ms_unit: 'ms', music_vol: '로컬 음악 볼륨', mute_game: '실행 중에는 게임 자체 배경음악 끄기 (효과음은 유지)',
  scene_enabled: '사용', team: '발동 조건', team_any: '양 팀 모두', team_ally: '우리 팀', team_enemy: '상대 팀', team_self: '나',
  team_involved: '내 처치 또는 어시스트', game_vol: '재생 중 게임 볼륨',
  auto_update: '시작할 때 업데이트 확인', check_now: '지금 확인', up_to_date: '최신 버전입니다 ({v})',
  update_available: '새 버전 {v}이(가) 있습니다', update_btn: '다운로드 후 설치', later: '나중에', updating: '업데이트 다운로드 중…',
  update_failed: '업데이트 실패: {x}', current_version: '현재 버전 {v}',
  league_path: 'LoL 클라이언트 폴더', open_config: '설정 파일 열기', saved: '설정을 저장했습니다',
  wz_welcome: 'Seamstress에 오신 것을 환영합니다', wz_lang: '언어를 선택하세요', wz_player: '어떤 플레이어로 음악을 듣나요?',
  wz_player_hint: '하나를 고르고 "테스트 재생"을 누르면 Seamstress가 플레이어를 열어 곡을 재생합니다. 소리가 들리면 완료입니다.',
  wz_heard: '들려요, 이걸로 할게요', wz_not_heard: '안 들려요', wz_done: '준비 완료! LoL 클라이언트를 열면 음악이 자동으로 따라갑니다.',
  next: '다음', back: '이전', finish: '시작하기', skip: '건너뛰기',
  test_ok: '{p}에서 재생 중입니다. 들리나요?', test_running: '{p}을(를) 열었지만 소리가 감지되지 않았습니다. 음악이 들린다면 그대로 확인해도 됩니다.',
  test_fail: '{p}을(를) 열지 못했습니다. 설치와 로그인을 확인하고, 필요하면 직접 연 뒤 다시 시도하세요.',
},
};

// 场景名（Still here 在所有语言里保持英文）
const SCENE_NAMES = {
  zh: {lobby:'大厅', matchmaking:'匹配中', champ_select:'BP / 载入', rift:'峡谷常态', first_blood:'第一滴血', dragon:'小龙',
       voidgrubs:'虚空巢虫', baron:'大龙', elder_dragon:'远古龙', last_alive:'Still here', ally_wipe:'己方团灭',
       enemy_wipe:'对方团灭', solo_kill:'单杀', double_kill:'双杀', triple_kill:'三杀', quadra_kill:'四杀', pentakill:'五杀', victory:'胜利结算', defeat:'战败结算'},
  en: {lobby:'Lobby', matchmaking:'Matchmaking', champ_select:'Draft / Loading', rift:'On the Rift', first_blood:'First Blood',
       dragon:'Dragon', voidgrubs:'Voidgrubs', baron:'Baron', elder_dragon:'Elder Dragon', last_alive:'Still here',
       ally_wipe:'Team wiped', enemy_wipe:'Enemy wiped', solo_kill:'Solo kill', double_kill:'Double kill', triple_kill:'Triple kill', quadra_kill:'Quadra kill', pentakill:'Pentakill', victory:'Victory', defeat:'Defeat'},
  es: {lobby:'Sala', matchmaking:'Buscando partida', champ_select:'Selección / Carga', rift:'En la Grieta', first_blood:'Primera sangre',
       dragon:'Dragón', voidgrubs:'Larvas del Vacío', baron:'Barón', elder_dragon:'Dragón Ancestral', last_alive:'Still here',
       ally_wipe:'Equipo aniquilado', enemy_wipe:'Enemigos aniquilados', solo_kill:'Asesinato en solitario', double_kill:'Doble asesinato', triple_kill:'Triple asesinato', quadra_kill:'Cuádruple asesinato', pentakill:'Pentakill', victory:'Victoria', defeat:'Derrota'},
  ja: {lobby:'ロビー', matchmaking:'マッチング中', champ_select:'ピック / ロード', rift:'リフト', first_blood:'ファーストブラッド',
       dragon:'ドラゴン', voidgrubs:'ヴォイドグラブ', baron:'バロン', elder_dragon:'エルダードラゴン', last_alive:'Still here',
       ally_wipe:'味方全滅', enemy_wipe:'敵全滅', solo_kill:'ソロキル', double_kill:'ダブルキル', triple_kill:'トリプルキル', quadra_kill:'クアドラキル', pentakill:'ペンタキル', victory:'勝利', defeat:'敗北'},
  ko: {lobby:'로비', matchmaking:'매칭 중', champ_select:'밴픽 / 로딩', rift:'협곡', first_blood:'첫 번째 킬',
       dragon:'드래곤', voidgrubs:'공허 유충', baron:'바론', elder_dragon:'장로 드래곤', last_alive:'Still here',
       ally_wipe:'아군 전멸', enemy_wipe:'적군 전멸', solo_kill:'솔로 킬', double_kill:'더블 킬', triple_kill:'트리플 킬', quadra_kill:'쿼드라 킬', pentakill:'펜타킬', victory:'승리', defeat:'패배'},
};

const PHASE_NAMES = {
  zh: {None:'未连接', Home:'客户端主页', Lobby:'大厅', Matchmaking:'匹配中', ReadyCheck:'找到对局', ChampSelect:'英雄选择',
       GameStart:'载入中', InProgress:'对局中', WaitingForStats:'结算中', PreEndOfGame:'结算中', EndOfGame:'结算', Reconnect:'重连'},
  en: {None:'Not connected', Home:'Home', Lobby:'Lobby', Matchmaking:'In queue', ReadyCheck:'Match found', ChampSelect:'Champ select',
       GameStart:'Loading', InProgress:'In game', WaitingForStats:'Post-game', PreEndOfGame:'Post-game', EndOfGame:'Post-game', Reconnect:'Reconnect'},
  es: {None:'Sin conexión', Home:'Inicio', Lobby:'Sala', Matchmaking:'En cola', ReadyCheck:'Partida encontrada', ChampSelect:'Selección',
       GameStart:'Cargando', InProgress:'En partida', WaitingForStats:'Fin de partida', PreEndOfGame:'Fin de partida', EndOfGame:'Fin de partida', Reconnect:'Reconectando'},
  ja: {None:'未接続', Home:'ホーム', Lobby:'ロビー', Matchmaking:'マッチング中', ReadyCheck:'マッチ成立', ChampSelect:'チャンピオン選択',
       GameStart:'ロード中', InProgress:'試合中', WaitingForStats:'試合終了', PreEndOfGame:'試合終了', EndOfGame:'試合終了', Reconnect:'再接続'},
  ko: {None:'연결 안 됨', Home:'홈', Lobby:'로비', Matchmaking:'매칭 중', ReadyCheck:'매치 수락', ChampSelect:'챔피언 선택',
       GameStart:'로딩 중', InProgress:'게임 중', WaitingForStats:'게임 종료', PreEndOfGame:'게임 종료', EndOfGame:'게임 종료', Reconnect:'재접속'},
};

const PLAYER_NAMES = {
  netease: {zh:'网易云音乐', en:'NetEase Cloud Music', es:'NetEase Cloud Music', ja:'NetEase Cloud Music', ko:'NetEase Cloud Music'},
  qqmusic: {zh:'QQ音乐', en:'QQ Music', es:'QQ Music', ja:'QQ Music', ko:'QQ Music'},
  spotify: {zh:'Spotify', en:'Spotify', es:'Spotify', ja:'Spotify', ko:'Spotify'},
  applemusic: {zh:'Apple Music', en:'Apple Music', es:'Apple Music', ja:'Apple Music', ko:'Apple Music'},
  kugou: {zh:'酷狗音乐', en:'Kugou Music', es:'Kugou Music', ja:'Kugou Music', ko:'Kugou Music'},
};

let LANG = 'zh';
function t(key, vars) {
  let s = (I18N[LANG] && I18N[LANG][key]) || (LANG === 'zh' ? '' : I18N.en[key]) || I18N.zh[key] || key;   // es / ja / ko 缺键回退英文（F.1）
  if (vars) for (const k in vars) s = s.split('{' + k + '}').join(vars[k]);
  return s;
}
function sceneName(id) { return (SCENE_NAMES[LANG] || SCENE_NAMES.zh)[id] || id; }
function phaseName(p) { return (PHASE_NAMES[LANG] || PHASE_NAMES.zh)[p] || p; }
function playerName(p) { return (PLAYER_NAMES[p] || {})[LANG] || p; }
function applyI18n(root) {
  (root || document).querySelectorAll('[data-i18n-title]').forEach(e => e.title = t(e.dataset.i18nTitle));
  (root || document).querySelectorAll('[data-i18n]').forEach(e => e.textContent = t(e.dataset.i18n));
  (root || document).querySelectorAll('[data-i18n-ph]').forEach(e => e.placeholder = t(e.dataset.i18nPh));
  document.documentElement.lang = {zh: 'zh-CN', en: 'en', es: 'es', ja: 'ja', ko: 'ko'}[LANG] || 'zh-CN';
}

// v1.0.8 补充
const I18N_EXTRA = {
  zh: {filter_ph: '筛选歌曲库', current_pick: '当前：{x}', empty_pl: '这个歌单还没有歌', open_release: '查看发布页',
       bad_link: '看不懂这个链接。请在网易云里用“分享 › 复制链接”，支持歌曲和歌单。', not_custom: '只有自建歌单可以改歌曲',
       no_custom_pl: '还没有自建歌单，先用选中的歌新建一个吧', pl_songs: '歌单里的歌', none_pick: '没有设置音乐',
       preset_note: '预设歌单来自网易云，可以刷新但不能删除', sync_and_use: '同步并使用', remove_song: '从歌曲库删除',
       confirm_remove_n: '从歌曲库删除选中的 {n} 首歌？', vol_pct: '{n}%', downloading_pct: '正在下载更新… {n}%',
       installing: '正在安装，Seamstress 会自动重启', wz_step: '第 {a} / {b} 步', heard_q: '听到了吗？'},
  en: {filter_ph: 'Filter your library', current_pick: 'Current: {x}', empty_pl: 'This playlist is empty', open_release: 'Release page',
       bad_link: 'That link isn\'t recognized. In NetEase use "Share › Copy link" on a song or playlist.', not_custom: 'Only your own playlists can be edited',
       no_custom_pl: 'No playlists of your own yet. Create one from the selection first.', pl_songs: 'Songs in this playlist', none_pick: 'No music set',
       preset_note: 'Preset playlists come from NetEase; you can refresh them but not delete them', sync_and_use: 'Sync & use', remove_song: 'Remove from library',
       confirm_remove_n: 'Remove {n} selected songs from your library?', vol_pct: '{n}%', downloading_pct: 'Downloading update… {n}%',
       installing: 'Installing; Seamstress will restart', wz_step: 'Step {a} of {b}', heard_q: 'Can you hear it?'},
  es: {filter_ph: 'Filtrar biblioteca', current_pick: 'Actual: {x}', empty_pl: 'Esta lista está vacía', open_release: 'Página de la versión',
       bad_link: 'No se reconoce el enlace. En NetEase usa «Compartir › Copiar enlace» en una canción o lista.', not_custom: 'Solo puedes editar tus propias listas',
       no_custom_pl: 'Aún no tienes listas propias. Crea una con la selección.', pl_songs: 'Canciones de la lista', none_pick: 'Sin música',
       preset_note: 'Las listas predefinidas vienen de NetEase; se pueden actualizar pero no eliminar', sync_and_use: 'Sincronizar y usar', remove_song: 'Quitar de la biblioteca',
       confirm_remove_n: '¿Quitar {n} canciones de tu biblioteca?', vol_pct: '{n}%', downloading_pct: 'Descargando actualización… {n}%',
       installing: 'Instalando; Seamstress se reiniciará', wz_step: 'Paso {a} de {b}', heard_q: '¿Lo oyes?'},
  ja: {filter_ph: 'ライブラリを絞り込む', current_pick: '現在：{x}', empty_pl: 'このプレイリストは空です', open_release: 'リリースページ',
       bad_link: 'リンクを認識できません。NetEase で曲かプレイリストの「共有 › リンクをコピー」を使ってください。', not_custom: '編集できるのは自作プレイリストだけです',
       no_custom_pl: '自作プレイリストがまだありません。選択した曲から作成してください。', pl_songs: 'プレイリストの曲', none_pick: '音楽が未設定',
       preset_note: 'プリセットは NetEase のプレイリストです。更新はできますが削除はできません', sync_and_use: '同期して使う', remove_song: 'ライブラリから削除',
       confirm_remove_n: '選択した {n} 曲をライブラリから削除しますか？', vol_pct: '{n}%', downloading_pct: 'アップデートをダウンロード中… {n}%',
       installing: 'インストール中。Seamstress は再起動します', wz_step: 'ステップ {a} / {b}', heard_q: '聞こえますか？'},
  ko: {filter_ph: '라이브러리 검색', current_pick: '현재: {x}', empty_pl: '이 플레이리스트는 비어 있습니다', open_release: '릴리스 페이지',
       bad_link: '링크를 인식할 수 없습니다. NetEase에서 곡이나 플레이리스트의 "공유 › 링크 복사"를 사용하세요.', not_custom: '직접 만든 플레이리스트만 편집할 수 있습니다',
       no_custom_pl: '아직 직접 만든 플레이리스트가 없습니다. 선택한 곡으로 먼저 만들어 보세요.', pl_songs: '플레이리스트 곡', none_pick: '음악 미설정',
       preset_note: '프리셋은 NetEase 플레이리스트입니다. 새로 고칠 수는 있지만 삭제할 수는 없습니다', sync_and_use: '동기화 후 사용', remove_song: '라이브러리에서 삭제',
       confirm_remove_n: '선택한 {n}곡을 라이브러리에서 삭제할까요?', vol_pct: '{n}%', downloading_pct: '업데이트 다운로드 중… {n}%',
       installing: '설치 중입니다. Seamstress가 다시 시작됩니다', wz_step: '{a} / {b} 단계', heard_q: '들리나요?'},
};
for (const k in I18N_EXTRA) Object.assign(I18N[k], I18N_EXTRA[k]);

// v1.0.9 补充：同步进度、新手教程
const I18N_109 = {
  zh: {syncing_x: '正在同步「{x}」', syncing_bg: '正在同步歌单', sync_fetch: '正在获取歌单…', sync_n: '{a} / {b} 首',
       sync_busy: '正在同步，请等这一次完成', sync_failed: '同步失败：请检查网络，或确认歌单是公开的',
       tut_scenes_title: '这些时刻会自动换歌', tut_scenes_body: '每张卡片是一个时刻。之后点卡片就能给它选歌或歌单，点 ▶ 试听。不想要的时刻在下面点一下就能关掉，关掉的卡片会变成暗红色。',
       tut_rules_title: '切歌规则', tut_rules_body: '这些规则让音乐有存在感但不吵。默认值适合大多数人，之后也可以在设置里改。',
       rule_min_desc: '一首歌开始后至少放这么久，才会被别的时刻切走。', rule_event_desc: '事件发生后，在这段时间里等音乐的小节开头再切；等不到就这次不切。',
       rule_phase_desc: '进大厅、BP、开局时最多等这么久找切换点，找不到也照样切。', rule_beat_desc: '实时分析节拍，在小节开头或停顿处切换，听起来更自然。',
       skip_step: '跳过这一步', tut_off: '已关闭'},
  en: {syncing_x: 'Syncing "{x}"', syncing_bg: 'Syncing playlists', sync_fetch: 'Fetching the playlist…', sync_n: '{a} / {b} songs',
       sync_busy: 'A sync is already running; please wait for it to finish', sync_failed: 'Sync failed. Check your connection, or make sure the playlist is public.',
       tut_scenes_title: 'These moments switch the music', tut_scenes_body: 'Each card is a moment. Later, click a card to pick its song or playlist, or ▶ to preview it. Click a moment below to turn it off; switched-off cards turn dark red.',
       tut_rules_title: 'Switching rules', tut_rules_body: 'These rules keep the music noticeable without being noisy. The defaults suit most people, and you can change them in Settings later.',
       rule_min_desc: 'A song plays at least this long before another moment can take over.', rule_event_desc: 'After an event, wait this long for a bar start; if none comes, skip this switch.',
       rule_phase_desc: 'On lobby, champ select or game start, wait at most this long for a cut point, then switch anyway.', rule_beat_desc: 'Analyse the beat live and switch on a bar start or a pause, so it sounds natural.',
       skip_step: 'Skip this step', tut_off: 'Off'},
  es: {syncing_x: 'Sincronizando «{x}»', syncing_bg: 'Sincronizando listas', sync_fetch: 'Obteniendo la lista…', sync_n: '{a} / {b} canciones',
       sync_busy: 'Ya hay una sincronización en curso; espera a que termine', sync_failed: 'Error al sincronizar. Revisa tu conexión o que la lista sea pública.',
       tut_scenes_title: 'Estos momentos cambian la música', tut_scenes_body: 'Cada tarjeta es un momento. Luego, haz clic en una tarjeta para elegir su canción o lista, o en ▶ para escucharla. Haz clic abajo para desactivar un momento; las tarjetas desactivadas se ven en rojo oscuro.',
       tut_rules_title: 'Reglas de cambio', tut_rules_body: 'Estas reglas hacen que la música se note sin molestar. Los valores por defecto sirven para casi todos y puedes cambiarlos luego en Ajustes.',
       rule_min_desc: 'Una canción suena al menos este tiempo antes de que otro momento la reemplace.', rule_event_desc: 'Tras un evento, esperar este tiempo a un inicio de compás; si no llega, no se cambia.',
       rule_phase_desc: 'En sala, selección o inicio de partida, esperar como mucho este tiempo y luego cambiar igualmente.', rule_beat_desc: 'Analizar el ritmo en directo y cambiar al inicio de un compás o en una pausa.',
       skip_step: 'Omitir este paso', tut_off: 'Desactivado'},
  ja: {syncing_x: '「{x}」を同期中', syncing_bg: 'プレイリストを同期中', sync_fetch: 'プレイリストを取得中…', sync_n: '{a} / {b} 曲',
       sync_busy: '同期中です。完了までお待ちください', sync_failed: '同期に失敗しました。接続を確認するか、プレイリストが公開されているか確認してください。',
       tut_scenes_title: 'この場面で音楽が切り替わります', tut_scenes_body: '各カードが一つの場面です。あとでカードをクリックして曲やプレイリストを選んだり、▶ で試聴できます。不要な場面は下でクリックしてオフに。オフのカードは暗い赤になります。',
       tut_rules_title: '切り替えルール', tut_rules_body: '音楽を目立たせつつ、うるさくしないためのルールです。初期値でほとんどの人に合います。あとで設定から変更できます。',
       rule_min_desc: '曲が始まってから最低この時間は、別の場面に切り替わりません。', rule_event_desc: 'イベント後、この時間内に小節の頭を待って切り替えます。来なければ今回は切り替えません。',
       rule_phase_desc: 'ロビー・ピック・試合開始では最大この時間待ち、見つからなくても切り替えます。', rule_beat_desc: 'ビートをリアルタイムで解析し、小節の頭や間で切り替えます。',
       skip_step: 'このステップをスキップ', tut_off: 'オフ'},
  ko: {syncing_x: '"{x}" 동기화 중', syncing_bg: '플레이리스트 동기화 중', sync_fetch: '플레이리스트 가져오는 중…', sync_n: '{a} / {b}곡',
       sync_busy: '이미 동기화 중입니다. 끝날 때까지 기다려 주세요', sync_failed: '동기화 실패. 연결을 확인하거나 플레이리스트가 공개인지 확인하세요.',
       tut_scenes_title: '이 순간들에 음악이 바뀝니다', tut_scenes_body: '카드 하나가 한 순간입니다. 나중에 카드를 클릭해 곡이나 플레이리스트를 고르거나 ▶로 미리 들을 수 있습니다. 원하지 않는 순간은 아래에서 클릭해 끄세요. 꺼진 카드는 어두운 빨간색으로 표시됩니다.',
       tut_rules_title: '전환 규칙', tut_rules_body: '음악이 존재감 있되 시끄럽지 않게 하는 규칙입니다. 기본값이 대부분에게 맞으며, 나중에 설정에서 바꿀 수 있습니다.',
       rule_min_desc: '곡이 시작되면 최소 이 시간 동안은 다른 순간으로 바뀌지 않습니다.', rule_event_desc: '이벤트 후 이 시간 안에 마디 시작을 기다려 전환하고, 없으면 이번엔 바꾸지 않습니다.',
       rule_phase_desc: '로비·밴픽·게임 시작 때 최대 이 시간 동안 전환점을 기다리고, 없으면 그냥 바꿉니다.', rule_beat_desc: '비트를 실시간으로 분석해 마디 시작이나 쉼표에서 전환합니다.',
       skip_step: '이 단계 건너뛰기', tut_off: '꺼짐'},
};
for (const k in I18N_109) Object.assign(I18N[k], I18N_109[k]);

// v1.0.10：新的切歌规则、淡入淡出开关
const I18N_110 = {
  zh: {min_play: '同级事件接连发生时，每首至少放', event_delay: '事件被挡住时最多排队', phase_wait: '阶段变化最多等小节开头',
       rule_min_desc: '更重要的事件（团灭、五杀、胜负）会立刻打断，不受这个限制；只有同级的事件才要等当前这首放够。胜负歌也会至少放这么久再回大厅。',
       rule_event_desc: '事件被更重要的歌挡住时，最多等这么久，过了这次就不放了。', rule_phase_desc: '进大厅、BP、开局时马上换歌，最多等这么久找小节开头，找不到也照样切。',
       music_fade: '换歌时对播放器音量淡入淡出（默认关；开着可能会感觉音量忽大忽小）'},
  en: {min_play: 'When similar events pile up, play each song at least', event_delay: 'A blocked event can wait in line up to', phase_wait: 'On phase change, wait for a bar start up to',
       rule_min_desc: 'Bigger events (team wipes, pentakill, victory / defeat) cut in right away and ignore this. Only events of the same rank wait for the current song. Victory / defeat songs also play at least this long before the lobby music returns.',
       rule_event_desc: 'If a more important song is playing, an event waits at most this long and is then skipped.', rule_phase_desc: 'Lobby, champ select and game start switch right away, waiting at most this long for a bar start.',
       music_fade: "Fade the player's volume in and out when switching (off by default; it can make the volume seem to swell and dip)"},
  es: {min_play: 'Si se acumulan eventos del mismo nivel, cada canción suena al menos', event_delay: 'Un evento bloqueado espera como máximo', phase_wait: 'Al cambiar de fase, esperar un compás como máximo',
       rule_min_desc: 'Los eventos más importantes (aniquilaciones, pentakill, victoria / derrota) interrumpen al momento. Solo los del mismo nivel esperan a la canción actual. Las canciones de victoria / derrota también suenan al menos este tiempo.',
       rule_event_desc: 'Si suena algo más importante, el evento espera como máximo este tiempo y luego se descarta.', rule_phase_desc: 'Sala, selección e inicio de partida cambian enseguida, esperando como máximo este tiempo a un compás.',
       music_fade: 'Fundido del volumen del reproductor al cambiar (desactivado por defecto; puede hacer que el volumen suba y baje)'},
  ja: {min_play: '同じ重要度のイベントが続くとき、各曲の最低再生時間', event_delay: '待たされたイベントの最大待機時間', phase_wait: 'フェーズ変化時に小節の頭を待つ最大時間',
       rule_min_desc: 'より重要なイベント（全滅・ペンタキル・勝敗）はすぐに割り込みます。同じ重要度のイベントだけが今の曲を待ちます。勝敗の曲もこの時間は流してからロビーに戻ります。',
       rule_event_desc: 'より重要な曲が流れているとき、イベントは最大この時間待ち、過ぎたら今回は流しません。', rule_phase_desc: 'ロビー・ピック・試合開始はすぐ切り替え、小節の頭を最大この時間待ちます。',
       music_fade: '切り替え時にプレイヤーの音量をフェード（初期はオフ。オンだと音量が上下して聞こえることがあります）'},
  ko: {min_play: '같은 등급 이벤트가 이어질 때 곡당 최소 재생', event_delay: '막힌 이벤트의 최대 대기', phase_wait: '단계 변경 시 마디 시작 최대 대기',
       rule_min_desc: '더 중요한 이벤트(전멸, 펜타킬, 승패)는 바로 끼어들며 이 제한을 받지 않습니다. 같은 등급의 이벤트만 현재 곡을 기다립니다. 승패 곡도 최소 이 시간은 재생한 뒤 로비로 돌아갑니다.',
       rule_event_desc: '더 중요한 곡이 재생 중이면 이벤트는 최대 이 시간 기다리고, 지나면 이번엔 건너뜁니다.', rule_phase_desc: '로비·밴픽·게임 시작은 바로 바꾸며, 마디 시작을 최대 이 시간 기다립니다.',
       music_fade: '전환할 때 플레이어 볼륨 페이드(기본 꺼짐. 켜면 볼륨이 커졌다 작아지는 것처럼 들릴 수 있음)'},
};
for (const k in I18N_110) Object.assign(I18N[k], I18N_110[k]);

// v1.0.13：调试模式、窗口按钮
const I18N_113 = {
  zh: {debug_mode: '调试模式（在底栏显示日志和诊断）', win_min: '最小化', win_max: '最大化 / 还原', win_close: '关闭'},
  en: {debug_mode: 'Debug mode (show the log and diagnostics in the bottom bar)', win_min: 'Minimize', win_max: 'Maximize / restore', win_close: 'Close'},
  es: {debug_mode: 'Modo depuración (mostrar registro y diagnóstico abajo)', win_min: 'Minimizar', win_max: 'Maximizar / restaurar', win_close: 'Cerrar'},
  ja: {debug_mode: 'デバッグモード（下のバーにログと診断を表示）', win_min: '最小化', win_max: '最大化 / 元に戻す', win_close: '閉じる'},
  ko: {debug_mode: '디버그 모드(아래 막대에 로그와 진단 표시)', win_min: '최소화', win_max: '최대화 / 복원', win_close: '닫기'},
};
for (const k in I18N_113) Object.assign(I18N[k], I18N_113[k]);
const I18N_114 = {
  zh: {sec_party: '组队同步', party_sync: '组队时和队友一起放同一首歌', party_relay: '中转地址',
    party_relay_ph: 'https://seamstress-relay.你的名字.workers.dev',
    party_hint: '同一个队伍里都开着 Seamstress、并且填了同一个中转地址的人会自动连在一起。中转需要先部署一次（免费）：运行 relay 文件夹里的 deploy_windows.bat 或 deploy_mac.command，把它最后显示的地址填在这里，再发给队友。只有用网易云音乐的人能跟着放。',
    party_status: '状态：{x}', party_chip: '组队', party_off: '未开启', party_solo: '队伍里只有你在用', party_leader: '你是领队',
    party_follow: '跟随 {n}', party_choose: '选择统一设置', party_unsupported: '需要网易云才能跟随', party_err: '连不上中转',
    party_title: '组队同步', party_desc_choose: '队友的设置（场景 / 歌单 / 播放器）不一样。选一个人，大家都按他的设置放歌：',
    party_desc: '大家按领队的设置放歌，领队换歌时所有人一起换。可以随时改选：', party_use: '用这个人的设置',
    party_is_leader: '领队', party_me: '你', party_same: '设置和你一样', party_diff: '设置不同', party_need_netease: '不是网易云，不能当领队'},
  en: {sec_party: 'Party sync', party_sync: 'Play the same song as your party', party_relay: 'Relay URL',
    party_relay_ph: 'https://seamstress-relay.your-name.workers.dev',
    party_hint: 'Everyone in the same party who runs Seamstress with the same relay URL is connected automatically. Deploy the relay once (free): run deploy_windows.bat or deploy_mac.command in the relay folder, paste the URL it prints here and send it to your friends. Only NetEase Cloud Music users can follow along.',
    party_status: 'Status: {x}', party_chip: 'Party', party_off: 'Off', party_solo: 'Only you are using it', party_leader: 'You lead',
    party_follow: 'Following {n}', party_choose: 'Pick a setup', party_unsupported: 'Needs NetEase to follow', party_err: 'Relay unreachable',
    party_title: 'Party sync', party_desc_choose: 'Your party has different setups (scenes / playlists / player). Pick one person; everyone plays by their setup:',
    party_desc: 'Everyone plays by the leader\'s setup and switches songs together. You can change it any time:', party_use: 'Use this setup',
    party_is_leader: 'Leader', party_me: 'You', party_same: 'Same as yours', party_diff: 'Different setup', party_need_netease: 'Not NetEase, can\'t lead'},
  es: {sec_party: 'Sincronizar grupo', party_sync: 'Reproducir la misma canción que tu grupo', party_relay: 'URL del relé',
    party_relay_ph: 'https://seamstress-relay.tu-nombre.workers.dev',
    party_hint: 'Quienes estén en el mismo grupo con Seamstress y la misma URL se conectan solos. Despliega el relé una vez (gratis): ejecuta deploy_windows.bat o deploy_mac.command de la carpeta relay, pega aquí la URL que muestra y compártela. Solo quien use NetEase Cloud Music puede seguir.',
    party_status: 'Estado: {x}', party_chip: 'Grupo', party_off: 'Desactivado', party_solo: 'Solo tú lo usas', party_leader: 'Eres el líder',
    party_follow: 'Siguiendo a {n}', party_choose: 'Elegir configuración', party_unsupported: 'Hace falta NetEase', party_err: 'Relé inaccesible',
    party_title: 'Sincronizar grupo', party_desc_choose: 'Tu grupo tiene configuraciones distintas. Elige a una persona y todos usarán la suya:',
    party_desc: 'Todos siguen la configuración del líder y cambian de canción a la vez. Puedes cambiarlo cuando quieras:', party_use: 'Usar esta',
    party_is_leader: 'Líder', party_me: 'Tú', party_same: 'Igual que la tuya', party_diff: 'Distinta', party_need_netease: 'No usa NetEase, no puede liderar'},
  ja: {sec_party: 'パーティー同期', party_sync: 'パーティーで同じ曲を流す', party_relay: '中継 URL',
    party_relay_ph: 'https://seamstress-relay.your-name.workers.dev',
    party_hint: '同じパーティーで Seamstress を使い、同じ中継 URL を入れた人が自動でつながります。中継は一度だけ無料でデプロイ：relay フォルダの deploy_windows.bat か deploy_mac.command を実行し、表示された URL をここに貼って仲間に送ってください。NetEase Cloud Music の人だけが追従できます。',
    party_status: '状態：{x}', party_chip: 'パーティー', party_off: 'オフ', party_solo: '使っているのはあなただけ', party_leader: 'あなたがリーダー',
    party_follow: '{n} に追従', party_choose: '設定を選ぶ', party_unsupported: '追従には NetEase が必要', party_err: '中継に接続できません',
    party_title: 'パーティー同期', party_desc_choose: 'メンバーの設定が違います。一人を選ぶと、全員がその人の設定で再生します：',
    party_desc: '全員がリーダーの設定で再生し、一緒に曲を切り替えます。いつでも変更できます：', party_use: 'この設定を使う',
    party_is_leader: 'リーダー', party_me: 'あなた', party_same: 'あなたと同じ', party_diff: '設定が違う', party_need_netease: 'NetEase 以外はリーダー不可'},
  ko: {sec_party: '파티 동기화', party_sync: '파티원과 같은 곡 재생', party_relay: '중계 URL',
    party_relay_ph: 'https://seamstress-relay.your-name.workers.dev',
    party_hint: '같은 파티에서 Seamstress를 쓰고 같은 중계 URL을 넣은 사람끼리 자동으로 연결됩니다. 중계는 한 번만 무료로 배포하세요: relay 폴더의 deploy_windows.bat 또는 deploy_mac.command를 실행하고, 표시된 URL을 여기에 붙여 넣은 뒤 친구에게 보내세요. NetEase Cloud Music 사용자만 따라 재생할 수 있습니다.',
    party_status: '상태: {x}', party_chip: '파티', party_off: '꺼짐', party_solo: '혼자만 사용 중', party_leader: '내가 리더',
    party_follow: '{n} 따라가는 중', party_choose: '설정 선택', party_unsupported: '따라가려면 NetEase 필요', party_err: '중계에 연결할 수 없음',
    party_title: '파티 동기화', party_desc_choose: '파티원의 설정이 다릅니다. 한 사람을 고르면 모두 그 사람의 설정으로 재생합니다:',
    party_desc: '모두 리더의 설정으로 재생하고 함께 곡을 바꿉니다. 언제든 바꿀 수 있습니다:', party_use: '이 설정 사용',
    party_is_leader: '리더', party_me: '나', party_same: '내 설정과 같음', party_diff: '설정 다름', party_need_netease: 'NetEase가 아니라 리더 불가'},
};
for (const k in I18N_114) Object.assign(I18N[k], I18N_114[k]);
const I18N_115 = {
  zh: {secsub_general: '界面语言', secsub_player: '用哪个播放器放音乐', secsub_rules: '什么时候换歌、等多久', secsub_sound: '音量和游戏声音',
    secsub_scenes: '每个时刻开不开、谁触发、游戏音量', secsub_party: '和队友一起听同一首歌', secsub_update: '版本和自动更新', secsub_adv: '路径、调试和配置文件',
    lang_d: '界面上所有文字使用的语言。', music_vol: '本地音乐音量', music_vol_d: '导入的本地 BGM 和音效的音量。',
    mute_game: '关闭游戏自带音乐', mute_game_d: '运行期间关掉英雄联盟自己的背景音乐，技能和语音音效保留，退出时恢复。',
    fade_out_d: '音乐切进来时，游戏声音压低用的时间。', fade_in_d: '音乐结束后，游戏声音恢复用的时间。',
    music_fade: '换歌时淡入淡出', music_fade_d: '默认关：直接切歌，音量不会忽大忽小。',
    auto_update_d: '打开时去 GitHub 看有没有新版本。', league_path_d: '自动找不到客户端时才需要填，填 lockfile 所在的文件夹。',
    debug_mode: '调试模式', debug_mode_d: '在底栏显示日志和诊断（日志文件始终会写）。', party_sync_d: '同一个队伍里都开着 Seamstress 时一起放同一首歌。',
    config_file: '原始配置文件',
    import_title: '导入本地文件', import_bgm: '导入为 BGM', import_bgm_d: '和网易云的歌一样参与选歌和切换，可以放进歌单。',
    import_sfx: '导入为音效', import_sfx_d: '触发时立刻播放，正在放的 BGM 先压低，放完恢复。',
    import_hint: '支持 mp3 / ogg / wav / flac，也可以直接把文件拖到这里。', import_bad: '只支持 mp3、ogg、wav、flac 文件',
    importing: '正在导入 {n}/{total}：{x}', import_done: '已导入 {n} 个文件', kind_bgm: '本地 BGM', kind_sfx: '本地音效',
    kind_toggle: '点一下在 BGM 和音效之间切换', sfx_phase: '音效只能用在事件场景（第一滴血、大龙等），阶段场景请用 BGM'},
  en: {secsub_general: 'Interface language', secsub_player: 'Which app plays your music', secsub_rules: 'When to switch and how long to wait', secsub_sound: 'Volumes and game sound',
    secsub_scenes: 'Which moments are on, who triggers them, game volume', secsub_party: 'Listen to the same song as your party', secsub_update: 'Version and automatic updates', secsub_adv: 'Paths, debugging and the config file',
    lang_d: 'Language for everything in the interface.', music_vol: 'Local music volume', music_vol_d: 'Volume for imported local BGM and sound effects.',
    mute_game: "Turn off League's music", mute_game_d: "Mutes League's own background music while Seamstress runs. Ability and voice sounds stay. Restored on quit.",
    fade_out_d: 'How long the game sound takes to dip when music comes in.', fade_in_d: 'How long the game sound takes to come back after the music ends.',
    music_fade: 'Fade between songs', music_fade_d: 'Off by default: songs switch directly, without the volume swelling and dipping.',
    auto_update_d: 'Look for a new version on GitHub at startup.', league_path_d: "Only needed if the client isn't found automatically: the folder that holds the lockfile.",
    debug_mode: 'Debug mode', debug_mode_d: 'Show the log and diagnostics in the bottom bar (the log file is always written).', party_sync_d: 'When friends in your party also run Seamstress, play the same song together.',
    config_file: 'Raw config file',
    import_title: 'Import local files', import_bgm: 'Import as BGM', import_bgm_d: 'Picked and switched like NetEase songs, and can go in playlists.',
    import_sfx: 'Import as sound effect', import_sfx_d: 'Plays right away; the current BGM dips and comes back when it ends.',
    import_hint: 'mp3 / ogg / wav / flac. You can also drag files here.', import_bad: 'Only mp3, ogg, wav and flac files are supported',
    importing: 'Importing {n}/{total}: {x}', import_done: 'Imported {n} file(s)', kind_bgm: 'Local BGM', kind_sfx: 'Local SFX',
    kind_toggle: 'Click to switch between BGM and sound effect', sfx_phase: 'Sound effects only work on event moments (First blood, Baron...). Use BGM for phases.'},
  es: {secsub_general: 'Idioma de la interfaz', secsub_player: 'Qué app reproduce tu música', secsub_rules: 'Cuándo cambiar y cuánto esperar', secsub_sound: 'Volúmenes y sonido del juego',
    secsub_scenes: 'Qué momentos están activos, quién los activa y el volumen del juego', secsub_party: 'Escucha la misma canción que tu grupo', secsub_update: 'Versión y actualizaciones', secsub_adv: 'Rutas, depuración y archivo de configuración',
    lang_d: 'Idioma de toda la interfaz.', music_vol: 'Volumen de música local', music_vol_d: 'Volumen de la música y efectos locales importados.',
    mute_game: 'Quitar la música del juego', mute_game_d: 'Silencia la música de fondo de League mientras Seamstress funciona. Los efectos y voces se mantienen.',
    fade_out_d: 'Cuánto tarda en bajar el sonido del juego al entrar la música.', fade_in_d: 'Cuánto tarda en volver el sonido del juego al acabar la música.',
    music_fade: 'Fundido entre canciones', music_fade_d: 'Desactivado: las canciones cambian directamente, sin subidas y bajadas de volumen.',
    auto_update_d: 'Buscar una versión nueva en GitHub al abrir.', league_path_d: 'Solo si no se encuentra el cliente: la carpeta con el lockfile.',
    debug_mode: 'Modo depuración', debug_mode_d: 'Muestra el registro y el diagnóstico abajo (el archivo de registro siempre se escribe).', party_sync_d: 'Si tu grupo también usa Seamstress, suena la misma canción para todos.',
    config_file: 'Archivo de configuración',
    import_title: 'Importar archivos locales', import_bgm: 'Importar como BGM', import_bgm_d: 'Se elige y cambia como las canciones de NetEase; puede ir en listas.',
    import_sfx: 'Importar como efecto', import_sfx_d: 'Suena al instante; la BGM baja y vuelve al terminar.',
    import_hint: 'mp3 / ogg / wav / flac. También puedes arrastrar archivos aquí.', import_bad: 'Solo se admiten mp3, ogg, wav y flac',
    importing: 'Importando {n}/{total}: {x}', import_done: '{n} archivo(s) importado(s)', kind_bgm: 'BGM local', kind_sfx: 'Efecto local',
    kind_toggle: 'Clic para cambiar entre BGM y efecto', sfx_phase: 'Los efectos solo sirven para eventos (Primera sangre, Barón...). Usa BGM para las fases.'},
  ja: {secsub_general: '表示言語', secsub_player: '音楽を再生するアプリ', secsub_rules: 'いつ切り替え、どれだけ待つか', secsub_sound: '音量とゲームの音',
    secsub_scenes: '各シーンのオン/オフ、発動条件、ゲーム音量', secsub_party: 'パーティーと同じ曲を聴く', secsub_update: 'バージョンと自動更新', secsub_adv: 'パス・デバッグ・設定ファイル',
    lang_d: '画面のすべての文字の言語。', music_vol: 'ローカル音楽の音量', music_vol_d: '取り込んだ BGM と効果音の音量。',
    mute_game: 'ゲームの BGM をオフ', mute_game_d: '起動中は LoL 自体の BGM を消します。スキル音やボイスはそのまま。終了時に戻します。',
    fade_out_d: '音楽が入るときにゲーム音を下げる時間。', fade_in_d: '音楽が終わってゲーム音を戻す時間。',
    music_fade: '曲の切り替えでフェード', music_fade_d: '既定はオフ：直接切り替え、音量が上下しません。',
    auto_update_d: '起動時に GitHub で新しいバージョンを確認。', league_path_d: 'クライアントが見つからない場合のみ：lockfile のあるフォルダー。',
    debug_mode: 'デバッグモード', debug_mode_d: '下のバーにログと診断を表示（ログファイルは常に記録）。', party_sync_d: 'パーティーの仲間も Seamstress を使っていれば同じ曲を流します。',
    config_file: '設定ファイル',
    import_title: 'ローカルファイルを取り込む', import_bgm: 'BGM として取り込む', import_bgm_d: 'NetEase の曲と同じように選曲・切り替えされ、プレイリストにも入れられます。',
    import_sfx: '効果音として取り込む', import_sfx_d: 'すぐに再生。流れている BGM を下げ、終わったら戻します。',
    import_hint: 'mp3 / ogg / wav / flac。ここにドラッグしても OK。', import_bad: 'mp3・ogg・wav・flac のみ対応',
    importing: '取り込み中 {n}/{total}：{x}', import_done: '{n} 個のファイルを取り込みました', kind_bgm: 'ローカル BGM', kind_sfx: 'ローカル効果音',
    kind_toggle: 'クリックで BGM と効果音を切り替え', sfx_phase: '効果音はイベント（ファーストブラッド、バロンなど）専用です。フェーズには BGM を使ってください。'},
  ko: {secsub_general: '인터페이스 언어', secsub_player: '음악을 재생할 앱', secsub_rules: '언제 바꾸고 얼마나 기다릴지', secsub_sound: '볼륨과 게임 소리',
    secsub_scenes: '각 순간 켜기/끄기, 발동 조건, 게임 볼륨', secsub_party: '파티원과 같은 곡 듣기', secsub_update: '버전과 자동 업데이트', secsub_adv: '경로, 디버그, 설정 파일',
    lang_d: '화면 전체에 쓰이는 언어.', music_vol: '로컬 음악 볼륨', music_vol_d: '가져온 로컬 BGM과 효과음의 볼륨.',
    mute_game: '게임 배경음 끄기', mute_game_d: '실행 중에는 LoL 자체 배경음을 끕니다. 스킬음과 음성은 유지되며 종료 시 복원됩니다.',
    fade_out_d: '음악이 들어올 때 게임 소리를 줄이는 시간.', fade_in_d: '음악이 끝난 뒤 게임 소리를 되돌리는 시간.',
    music_fade: '곡 전환 시 페이드', music_fade_d: '기본값 꺼짐: 곡이 바로 바뀌어 볼륨이 출렁이지 않습니다.',
    auto_update_d: '시작할 때 GitHub에서 새 버전을 확인합니다.', league_path_d: '클라이언트를 자동으로 못 찾을 때만: lockfile이 있는 폴더.',
    debug_mode: '디버그 모드', debug_mode_d: '아래 막대에 로그와 진단 표시(로그 파일은 항상 기록).', party_sync_d: '파티원도 Seamstress를 쓰면 같은 곡을 함께 재생합니다.',
    config_file: '설정 파일',
    import_title: '로컬 파일 가져오기', import_bgm: 'BGM으로 가져오기', import_bgm_d: 'NetEase 곡처럼 선곡·전환되고 플레이리스트에도 넣을 수 있습니다.',
    import_sfx: '효과음으로 가져오기', import_sfx_d: '바로 재생되고, 재생 중인 BGM은 줄였다가 끝나면 되돌립니다.',
    import_hint: 'mp3 / ogg / wav / flac. 여기로 파일을 끌어다 놓아도 됩니다.', import_bad: 'mp3, ogg, wav, flac 파일만 지원합니다',
    importing: '가져오는 중 {n}/{total}: {x}', import_done: '파일 {n}개를 가져왔습니다', kind_bgm: '로컬 BGM', kind_sfx: '로컬 효과음',
    kind_toggle: '클릭해서 BGM / 효과음 전환', sfx_phase: '효과음은 이벤트(첫 킬, 바론 등)에만 쓸 수 있습니다. 단계에는 BGM을 쓰세요.'},
};
for (const k in I18N_115) Object.assign(I18N[k], I18N_115[k]);
const I18N_115B = {
  zh: {party_relay_d: '队伍里所有人要填同一个地址。没有的话，按下面的步骤在软件里做一个（5 分钟，免费）。',
    relay_copy: '复制给队友', relay_none: '还没有中转地址', relay_copied: '已复制，发给队友就行',
    relay_invite: '一起用 Seamstress 组队听歌：打开 设置 → 组队同步，把这个地址粘贴到“中转地址”，点保存。{u}',
    relay_test: '测试连接', relay_ok: '中转连上了', relay_bad: '连不上这个地址（刚部署的话等 1 分钟再试）',
    relay_guide_title: '没有中转地址？跟着做，一步一步来', relay_guide_sub: '整个队伍只要一个人做一次。做完地址会自动填好，再点“复制给队友”发出去。全程免费，不用装任何东西。',
    relay_s1: '注册一个 Cloudflare 账号', relay_s1_d: '点按钮打开 Cloudflare，用邮箱注册（已经有账号就直接登录）。注册完记得去邮箱点验证链接。', relay_s1_btn: '打开 Cloudflare',
    relay_s2: '创建一个“令牌”（相当于给 Seamstress 的临时钥匙）', relay_s2_btn: '打开令牌页面',
    relay_s2_1: '在打开的页面点蓝色按钮 <b>Create Token</b>（创建令牌）。',
    relay_s2_2: '找到 <b>Edit Cloudflare Workers</b>（编辑 Cloudflare Workers）这一行，点右边的 <b>Use template</b>（使用模板）。',
    relay_s2_3: '“Account Resources”选你的账号；“Zone Resources”选 <b>All zones</b>（所有区域）。其他都不用动。',
    relay_s2_4: '拉到最下面点 <b>Continue to summary</b>，再点 <b>Create Token</b>，然后点 <b>Copy</b> 复制那一长串字符。',
    relay_s3: '把令牌粘贴到这里，点“一键部署”', relay_s3_d: '令牌只用这一次，不会保存。部署完以后你可以在 Cloudflare 里把这个令牌删掉。',
    relay_token_ph: '粘贴刚才复制的令牌', relay_deploy: '一键部署',
    relay_step_account: '正在连接你的 Cloudflare 账号…', relay_step_upload: '正在上传中转程序…', relay_step_subdomain: '正在打开访问地址…', relay_step_done: '完成',
    relay_err_bad_token: '令牌不对或权限不够：请确认用的是“Edit Cloudflare Workers”模板，并且完整复制了。',
    relay_err_network: '连不上 Cloudflare，检查一下网络（或开着的加速器 / VPN）再试。', relay_err_api: 'Cloudflare 返回了错误', relay_err_no_account: '这个令牌看不到任何账号：第 2 步里“Account Resources”要选你的账号。',
    relay_done: '部署好了，地址已经填好并保存：{u}。现在点上面的“复制给队友”发给他们。新地址可能要等 1 分钟才能连上。',
    relay_s4: '让队友填上地址', relay_s4_d: '队友打开 Seamstress → 设置 → 组队同步，把你发的地址粘贴到“中转地址”，点保存。之后只要在同一个队伍里，就会自动连上。'},
  en: {party_relay_d: 'Everyone in the party needs the same address. No address yet? Make one below, right inside the app (5 minutes, free).',
    relay_copy: 'Copy for friends', relay_none: 'No relay address yet', relay_copied: 'Copied. Send it to your friends.',
    relay_invite: 'Party up with Seamstress: open Settings → Party sync, paste this into "Relay URL" and press Save. {u}',
    relay_test: 'Test', relay_ok: 'Relay is reachable', relay_bad: "Can't reach this address (if you just deployed, wait a minute)",
    relay_guide_title: 'No relay address? Follow these steps', relay_guide_sub: 'Only one person in the party does this, once. The address is filled in automatically; then press "Copy for friends". Free, nothing to install.',
    relay_s1: 'Make a Cloudflare account', relay_s1_d: 'Open Cloudflare and sign up with your email (or log in). Remember to click the verification link in your inbox.', relay_s1_btn: 'Open Cloudflare',
    relay_s2: 'Create a "token" (a temporary key for Seamstress)', relay_s2_btn: 'Open the token page',
    relay_s2_1: 'Click the blue <b>Create Token</b> button.',
    relay_s2_2: 'Find <b>Edit Cloudflare Workers</b> and click <b>Use template</b>.',
    relay_s2_3: 'Under "Account Resources" pick your account; under "Zone Resources" pick <b>All zones</b>. Leave the rest.',
    relay_s2_4: 'Scroll down, click <b>Continue to summary</b>, then <b>Create Token</b>, then <b>Copy</b>.',
    relay_s3: 'Paste the token here and press Deploy', relay_s3_d: 'The token is used once and not saved. You can delete it in Cloudflare afterwards.',
    relay_token_ph: 'Paste the token you copied', relay_deploy: 'Deploy',
    relay_step_account: 'Connecting to your Cloudflare account…', relay_step_upload: 'Uploading the relay…', relay_step_subdomain: 'Turning on the address…', relay_step_done: 'Done',
    relay_err_bad_token: 'The token is wrong or lacks permissions. Use the "Edit Cloudflare Workers" template and copy the whole token.',
    relay_err_network: "Can't reach Cloudflare. Check your network (or VPN) and try again.", relay_err_api: 'Cloudflare returned an error', relay_err_no_account: 'This token sees no account. In step 2, pick your account under "Account Resources".',
    relay_done: 'Deployed. The address is filled in and saved: {u}. Press "Copy for friends" above. A new address can take a minute to come online.',
    relay_s4: 'Your friends add the address', relay_s4_d: 'They open Seamstress → Settings → Party sync, paste the address into "Relay URL" and press Save. Whenever you are in the same party you connect automatically.'},
};
I18N_115B.es = Object.assign({}, I18N_115B.en, {relay_copy: 'Copiar para amigos', relay_deploy: 'Desplegar', relay_test: 'Probar',
  relay_guide_title: '¿Sin dirección de relé? Sigue estos pasos', relay_s1: 'Crea una cuenta de Cloudflare', relay_s2: 'Crea un "token" (una llave temporal)',
  relay_s3: 'Pega el token aquí y pulsa Desplegar', relay_s4: 'Tus amigos añaden la dirección', relay_s1_btn: 'Abrir Cloudflare', relay_s2_btn: 'Abrir la página de tokens'});
I18N_115B.ja = Object.assign({}, I18N_115B.en, {relay_copy: '仲間用にコピー', relay_deploy: 'デプロイ', relay_test: '接続テスト',
  relay_guide_title: '中継 URL がない？この手順でどうぞ', relay_s1: 'Cloudflare アカウントを作る', relay_s2: '「トークン」を作る（一時的な鍵）',
  relay_s3: 'トークンを貼り付けてデプロイ', relay_s4: '仲間が URL を入れる', relay_s1_btn: 'Cloudflare を開く', relay_s2_btn: 'トークンページを開く'});
I18N_115B.ko = Object.assign({}, I18N_115B.en, {relay_copy: '친구에게 복사', relay_deploy: '배포', relay_test: '연결 테스트',
  relay_guide_title: '중계 URL이 없나요? 이대로 따라 하세요', relay_s1: 'Cloudflare 계정 만들기', relay_s2: '"토큰" 만들기(임시 열쇠)',
  relay_s3: '토큰을 붙여 넣고 배포', relay_s4: '친구가 주소 입력', relay_s1_btn: 'Cloudflare 열기', relay_s2_btn: '토큰 페이지 열기'});
for (const k in I18N_115B) Object.assign(I18N[k], I18N_115B[k]);
const I18N_116 = {
  zh: {stream: '后台播放（不弹出网易云）', stream_d: 'Seamstress 自己播放网易云的歌，网易云窗口不会跳出来，也不会把你从游戏里切出去。第一次放某首歌要先下载几秒，之后有缓存。',
    stream_only: '放不了的歌直接换一首', stream_only_d: '会员歌（不登录只能试听）或你所在地区没有版权的歌，后台放不了。开着：换一首能后台放的，场景里一首都没有时才用网易云客户端（窗口会被藏回托盘）；关掉：这些歌都直接用客户端放。'},
  en: {stream: 'Background playback (no NetEase window)', stream_d: 'Seamstress plays NetEase songs itself, so the NetEase window never pops up and never pulls you out of the game. A song takes a few seconds to download the first time, then it is cached.',
    stream_only: 'Skip songs that can\'t play in the background', stream_only_d: 'VIP songs (preview only without login) and songs not licensed in your region can\'t play in the background. On: pick another song that can, and use the NetEase app (window sent back to the tray) only when a moment has none. Off: always use the NetEase app for them.'},
};
I18N_116.es = Object.assign({}, I18N_116.en, {stream: 'Reproducción en segundo plano (sin ventana de NetEase)', stream_only: 'Saltar canciones que no se pueden reproducir'});
I18N_116.ja = Object.assign({}, I18N_116.en, {stream: 'バックグラウンド再生（NetEase のウィンドウを出さない）', stream_only: '再生できない曲はスキップ'});
I18N_116.ko = Object.assign({}, I18N_116.en, {stream: '백그라운드 재생(NetEase 창 안 띄움)', stream_only: '재생할 수 없는 곡은 건너뛰기'});
for (const k in I18N_116) Object.assign(I18N[k], I18N_116[k]);
const I18N_119 = {
  zh: {pnote_spotify: '每个播放器有自己独立的歌曲库和场景设置。Spotify 没有免登录的搜索，请在 Spotify 里右键歌曲 / 专辑 / 歌单 → 分享 → 复制链接，粘贴到“添加歌曲”或“歌单”里。',
    pnote_applemusic: '每个播放器有自己独立的歌曲库和场景设置。可以搜索你 Apple Music 资料库里的歌、导入你的歌单（只在 Mac 上）。',
    pnote_qqmusic: 'QQ音乐没有能让 Seamstress 放指定歌曲的接口，只能播放 / 暂停它当前的队列。想给场景指定歌，请在“添加歌曲”里导入本地文件，或改用网易云 / Spotify。',
    pnote_kugou: '酷狗没有能让 Seamstress 放指定歌曲的接口，只能播放 / 暂停它当前的队列。想给场景指定歌，请在“添加歌曲”里导入本地文件，或改用网易云 / Spotify。',
    search_am_ph: '搜索你资料库里的歌名或歌手', search_am_hint: '搜索你 Apple Music 资料库里的歌；切到“歌单”可以导入你的歌单。',
    search_none_links: '这个播放器不能搜索：在下面粘贴链接，或导入本地文件。', search_none_local: '这个播放器不能放指定的歌：只能导入本地文件。',
    paste_sp_ph: '粘贴 Spotify 歌曲 / 专辑 / 歌单链接', sync_sp_ph: '粘贴 Spotify 歌单或专辑链接'},
  en: {pnote_spotify: 'Each player has its own library and scene setup. Spotify has no search without login: in Spotify, right-click a song / album / playlist → Share → Copy link, and paste it in "Add songs" or "Playlists".',
    pnote_applemusic: 'Each player has its own library and scene setup. You can search songs in your Apple Music library and import your playlists (Mac only).',
    pnote_qqmusic: "QQ Music has no way for Seamstress to play a specific song, only play / pause its current queue. To pick songs per scene, import local files in \"Add songs\", or use NetEase / Spotify.",
    pnote_kugou: "Kugou has no way for Seamstress to play a specific song, only play / pause its current queue. To pick songs per scene, import local files in \"Add songs\", or use NetEase / Spotify.",
    search_am_ph: 'Search your library by title or artist', search_am_hint: 'Search songs in your Apple Music library; switch to "Playlist" to import your playlists.',
    search_none_links: "This player can't search: paste a link below, or import local files.", search_none_local: "This player can't play specific songs: import local files instead.",
    paste_sp_ph: 'Paste a Spotify song / album / playlist link', sync_sp_ph: 'Paste a Spotify playlist or album link'},
};
I18N_119.es = I18N_119.en; I18N_119.ja = I18N_119.en; I18N_119.ko = I18N_119.en;
for (const k in I18N_119) Object.assign(I18N[k], I18N_119[k]);

const I18N_120 = {
  zh: {nobg_vip: '会员', nobg_other: '后台放不了', nobg_tip: '这首不能在后台播放（会员歌不登录只能试听，或你所在地区没有版权）。场景里只剩这种歌时，会用网易云客户端放（窗口会被藏回去）。'},
  en: {nobg_vip: 'VIP', nobg_other: 'No background', nobg_tip: "This song can't play in the background (VIP songs are preview-only without login, or it isn't licensed in your region). If a moment has only songs like this, the NetEase app plays it with its window hidden."},
};
I18N_120.es = I18N_120.ja = I18N_120.ko = I18N_120.en;
for (const k in I18N_120) Object.assign(I18N[k], I18N_120[k]);

const I18N_122 = {
  zh: {stream: '由 Seamstress 自己下载播放（实验）', stream_d: '默认关：用网易云客户端放（会员、版权歌都能放），它的窗口不会弹出来抢游戏焦点。打开后由 Seamstress 自己下载播放，但会员歌和你所在地区没版权的歌放不了。'},
  en: {stream: 'Let Seamstress download and play songs itself (experimental)', stream_d: "Off by default: the NetEase app plays the songs (VIP and licensed songs work) and its window is kept from popping up over the game. On: Seamstress downloads and plays songs itself, but VIP songs and songs not licensed in your region can't play."},
};
I18N_122.es = I18N_122.ja = I18N_122.ko = I18N_122.en;
for (const k in I18N_122) Object.assign(I18N[k], I18N_122[k]);

const I18N_124 = {zh: {pl_view: '查看歌曲（可以单独选一首）', pl_pick_hint: '点某首歌右边的“使用”，这个场景就只放这一首。'}, en: {pl_view: 'Show songs (pick a single one)', pl_pick_hint: 'Click "Use" next to a song to play only that song for this moment.'}};
I18N_124.es = I18N_124.ja = I18N_124.ko = I18N_124.en;
for (const k in I18N_124) Object.assign(I18N[k], I18N_124[k]);

const I18N_130 = {
  zh: {sec_report: '赛后战报', secsub_report: '每局结束自动发到 Discord，给队友安排称号',
    dc_report: '每局结束后发战报到 Discord', dc_report_d: '包含我方每个人的伤害、承伤、治疗、KDA，自动分配称号、隐藏称号，以及新解锁的成就。数据来自结算界面。',
    dc_webhook: 'Discord Webhook 地址', dc_webhook_d: '战报会发到这个 Webhook 所在的频道。这个地址相当于频道的发帖密码，不要公开。',
    dc_test: '发送测试', dc_none: '还没有填 Webhook 地址', dc_ok: '已发送，去 Discord 看看', dc_bad: '发送失败：{x}',
    dc_bad_url: '地址格式不对，应该以 https://discord.com/api/webhooks/ 开头',
    dc_enemy: '也列出对面的数据', dc_enemy_d: '关掉后战报里只有我方。',
    dc_guide_title: '怎么拿到 Webhook 地址',
    dc_guide_1: '在 Discord 里右键要发战报的频道 → 编辑频道 → 整合 → Webhook。',
    dc_guide_2: '点“新 Webhook”，起个名字，然后点“复制 Webhook URL”。',
    dc_guide_3: '粘贴到上面，点“发送测试”，再点右下角保存。',
    dc_titles_d: '100 个称号：18 个按队内表现分配（每人一个不重复，综合最好的标 MVP），82 个隐藏称号要满足特殊条件才出现。另有 16 个组队称号和 18 个累计成就。第一次触发会记进名人堂（底栏“名人堂”），保存在本机。'},
  en: {sec_report: 'Post-game report', secsub_report: 'Post each game to Discord and give teammates titles',
    dc_report: 'Post a report to Discord after every game', dc_report_d: "Damage, damage taken, healing and KDA for everyone on your team, with auto-assigned titles, hidden titles and newly unlocked achievements. Data comes from the end-of-game screen.",
    dc_webhook: 'Discord webhook URL', dc_webhook_d: "Reports go to this webhook's channel. Anyone with this URL can post there, so keep it private.",
    dc_test: 'Send test', dc_none: 'No webhook URL yet', dc_ok: 'Sent. Check Discord.', dc_bad: 'Could not send: {x}',
    dc_bad_url: 'That is not a webhook URL. It should start with https://discord.com/api/webhooks/',
    dc_enemy: 'Include the enemy team', dc_enemy_d: 'Turn off to post only your team.',
    dc_guide_title: 'How to get a webhook URL',
    dc_guide_1: 'In Discord, right-click the channel → Edit Channel → Integrations → Webhooks.',
    dc_guide_2: 'Click "New Webhook", name it, then "Copy Webhook URL".',
    dc_guide_3: 'Paste it above, click "Send test", then Save.',
    dc_titles_d: '100 titles: 18 are given by team ranking (one unique title each, best all-round player is MVP) and 82 are hidden until someone meets their condition. There are also 16 party titles and 18 achievements. First unlocks go into the Hall of Fame (bottom bar), saved on this computer.'},
};
I18N_130.es = I18N_130.ja = I18N_130.ko = I18N_130.en;
for (const k in I18N_130) Object.assign(I18N[k], I18N_130[k]);

const I18N_131 = {
  zh: {hof_title: '名人堂', hof_err: '读取名人堂失败', hof_tab_titles: '称号图鉴', hof_tab_party: '组队称号', hof_tab_ach: '累计成就',
    hof_normal: '普通称号（按队内表现分配）', hof_hidden: '隐藏称号', hof_locked: '还没有人触发过', hof_first: '首次触发 {d}',
    hof_party: '组队称号', hof_party_d: '和开黑队友一起达成，记录首次达成时的队友和数据',
    hof_empty: '还没有记录。打完一局后这里会出现你和开黑队友的成就。', hof_me: '（我）',
    hof_stats: '共 {g} 局 · 胜 {w} 局', hof_unlocked: '解锁于 {d}，首次达成：'},
  en: {hof_title: 'Hall of Fame', hof_err: 'Could not load the Hall of Fame', hof_tab_titles: 'Titles', hof_tab_party: 'Party titles', hof_tab_ach: 'Achievements',
    hof_normal: 'Titles (given by team ranking)', hof_hidden: 'Hidden titles', hof_locked: 'Nobody has earned this yet', hof_first: 'First earned {d}',
    hof_party: 'Party titles', hof_party_d: 'Earned together with your party. The first time is recorded with everyone\'s stats.',
    hof_empty: 'Nothing yet. After your next game, achievements for you and your party show up here.', hof_me: ' (me)',
    hof_stats: '{g} games · {w} wins', hof_unlocked: 'Unlocked {d}, first time:'},
};
I18N_131.es = I18N_131.ja = I18N_131.ko = I18N_131.en;
for (const k in I18N_131) Object.assign(I18N[k], I18N_131[k]);

const I18N_132 = {
  zh: {hof_sub: '名 人 堂 · 每 一 次 高 光 都 被 记 住', hof_k_titles: '称号收集', hof_k_party: '组队称号', hof_k_ach: '成就解锁', hof_k_games: '胜率 · {n} 局',
    hof_recent: '最近荣誉', hof_hint: '隐藏称号 · {c}类。达成条件后才会揭晓。', hof_unlocked2: '解锁于 {d}', hof_hint_party: '组队称号 · {c}类。和开黑队友一起达成后揭晓。', hof_hint_ach: '隐藏成就 · {c}类。达成后才会揭晓条件和进度。', hof_credit: '图标来自 game-icons.net（Lorc、Delapouite 等，CC BY 3.0）',
    hof_f_all: '全部', hof_f_got: '已解锁', hof_f_lock: '未解锁', hof_none: '这里还是空的', hof_normal_d: '每局按队内排名分配，总共获得次数',
    hof_ach_got: '已解锁', hof_ach_next: '进行中', rar_legendary: '传说', rar_epic: '史诗', rar_rare: '稀有'},
  en: {hof_sub: 'EVERY HIGHLIGHT, REMEMBERED', hof_k_titles: 'Titles', hof_k_party: 'Party titles', hof_k_ach: 'Achievements', hof_k_games: 'Win rate · {n} games',
    hof_recent: 'Recent honors', hof_hint: 'Hidden title · {c}. Revealed once someone earns it.', hof_unlocked2: 'Unlocked {d}', hof_hint_party: 'Party title · {c}. Revealed once you earn it with your party.', hof_hint_ach: 'Hidden achievement · {c}. The goal and progress show once you earn it.', hof_credit: 'Icons by game-icons.net (Lorc, Delapouite and others, CC BY 3.0)',
    hof_f_all: 'All', hof_f_got: 'Unlocked', hof_f_lock: 'Locked', hof_none: 'Nothing here yet', hof_normal_d: 'Given every game by team ranking, total times earned',
    hof_ach_got: 'Unlocked', hof_ach_next: 'In progress', rar_legendary: 'Legendary', rar_epic: 'Epic', rar_rare: 'Rare'},
};
I18N_132.es = I18N_132.ja = I18N_132.ko = I18N_132.en;
for (const k in I18N_132) Object.assign(I18N[k], I18N_132[k]);

// 2.0.2 三档稀有度（Amendment 7 / gate P4d：旧针织成就窗口的 rarityName('silver'|'gold'|'prism')）
const I18N_202R = {
  zh: {rar_silver: '白银', rar_gold: '黄金', rar_prism: '棱彩'},
  en: {rar_silver: 'Silver', rar_gold: 'Gold', rar_prism: 'Prismatic'},
};
I18N_202R.es = I18N_202R.ja = I18N_202R.ko = I18N_202R.en;
for (const k in I18N_202R) Object.assign(I18N[k], I18N_202R[k]);

const I18N_133 = {
  zh: {hof_view: '查看对局', hof_back: '返回名人堂', hof_kind_hidden: '隐藏称号', hof_kind_party: '组队称号', hof_kind_ach: '累计成就',
    hof_k_times: '累计触发', hof_k_first: '首次触发', hof_k_unlocked: '解锁日期', hof_k_progress: '目标 {n}',
    hof_sec_holder: '首次获得者', hof_sec_squad: '首次达成的队伍', hof_sec_unlocker: '解锁那一局', hof_sec_game: '那一局',
    hof_no_game: '这条记录早于对局详情功能，只保存了获得者的数据。', hof_win: '胜利', hof_lose: '失败',
    hof_team_mine: '我方', hof_team_enemy: '对方', hof_team_k: '{k} 击杀', hof_team_g: '经济 {g}',
    hof_c_player: '玩家', hof_c_dmg: '伤害', hof_c_taken: '承伤', hof_c_heal: '治疗', hof_c_gold: '经济', hof_c_cs: '补刀',
    hof_tag_me: '我', hof_tag_party: '开黑'},
  en: {hof_view: 'View game', hof_back: 'Back to Hall of Fame', hof_kind_hidden: 'Hidden title', hof_kind_party: 'Party title', hof_kind_ach: 'Achievement',
    hof_k_times: 'Times earned', hof_k_first: 'First earned', hof_k_unlocked: 'Unlocked', hof_k_progress: 'Goal {n}',
    hof_sec_holder: 'First earned by', hof_sec_squad: 'First squad', hof_sec_unlocker: 'Unlocking game', hof_sec_game: 'The game',
    hof_no_game: 'This record is older than game details, so only the player\'s stats were saved.', hof_win: 'Victory', hof_lose: 'Defeat',
    hof_team_mine: 'Your team', hof_team_enemy: 'Enemy team', hof_team_k: '{k} kills', hof_team_g: '{g} gold',
    hof_c_player: 'Player', hof_c_dmg: 'Damage', hof_c_taken: 'Taken', hof_c_heal: 'Healing', hof_c_gold: 'Gold', hof_c_cs: 'CS',
    hof_tag_me: 'Me', hof_tag_party: 'Party'},
};
I18N_133.es = I18N_133.ja = I18N_133.ko = I18N_133.en;
for (const k in I18N_133) Object.assign(I18N[k], I18N_133[k]);
// ---------- 每日塔罗 ----------
const TAROT_NAMES = {
  zh: ['愚者', '魔术师', '女祭司', '皇后', '皇帝', '教皇', '恋人', '战车', '力量', '隐士', '命运之轮', '正义', '倒吊人', '死神', '节制', '恶魔', '高塔', '星星', '月亮', '太阳', '审判', '世界'],
  en: ['The Fool', 'The Magician', 'The High Priestess', 'The Empress', 'The Emperor', 'The Hierophant', 'The Lovers', 'The Chariot', 'Strength', 'The Hermit', 'Wheel of Fortune', 'Justice', 'The Hanged Man', 'Death', 'Temperance', 'The Devil', 'The Tower', 'The Star', 'The Moon', 'The Sun', 'Judgement', 'The World'],
  es: ['El Loco', 'El Mago', 'La Sacerdotisa', 'La Emperatriz', 'El Emperador', 'El Sumo Sacerdote', 'Los Enamorados', 'El Carro', 'La Fuerza', 'El Ermitaño', 'La Rueda', 'La Justicia', 'El Colgado', 'La Muerte', 'La Templanza', 'El Diablo', 'La Torre', 'La Estrella', 'La Luna', 'El Sol', 'El Juicio', 'El Mundo'],
  ja: ['愚者', '魔術師', '女教皇', '女帝', '皇帝', '教皇', '恋人', '戦車', '力', '隠者', '運命の輪', '正義', '吊された男', '死神', '節制', '悪魔', '塔', '星', '月', '太陽', '審判', '世界'],
  ko: ['바보', '마법사', '여사제', '여황제', '황제', '교황', '연인', '전차', '힘', '은둔자', '운명의 수레바퀴', '정의', '매달린 사람', '죽음', '절제', '악마', '탑', '별', '달', '태양', '심판', '세계'],
};
// 小阿卡纳：四组花色 × 14 张（王牌、二…十、侍从、骑士、王后、国王）
const TAROT_MINOR = {
  zh: {suits: ['权杖', '圣杯', '宝剑', '星币'], name(s, r) { return this.suits[s] + ['王牌', '二', '三', '四', '五', '六', '七', '八', '九', '十', '侍从', '骑士', '王后', '国王'][r]; }},
  en: {suits: ['Wands', 'Cups', 'Swords', 'Pentacles'],
    name(s, r) { return ['Ace', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Page', 'Knight', 'Queen', 'King'][r] + ' of ' + this.suits[s]; }},
  es: {suits: ['Bastos', 'Copas', 'Espadas', 'Oros'],
    name(s, r) { return ['As', 'Dos', 'Tres', 'Cuatro', 'Cinco', 'Seis', 'Siete', 'Ocho', 'Nueve', 'Diez', 'Sota', 'Caballero', 'Reina', 'Rey'][r] + ' de ' + this.suits[s]; }},
  ja: {suits: ['ワンド', 'カップ', 'ソード', 'ペンタクル'],
    name(s, r) { return this.suits[s] + 'の' + ['エース', '2', '3', '4', '5', '6', '7', '8', '9', '10', 'ペイジ', 'ナイト', 'クイーン', 'キング'][r]; }},
  ko: {suits: ['완드', '컵', '소드', '펜타클'],
    name(s, r) { return this.suits[s] + ' ' + ['에이스', '2', '3', '4', '5', '6', '7', '8', '9', '10', '시종', '기사', '여왕', '왕'][r]; }},
};
const I18N_TAROT = {
  zh: {tarot_title: '今日塔罗', tarot_bind: '专属歌单', tarot_none: '— 不绑定 —', tarot_unsynced: '还没同步',
    tarot_intro: '选一个歌单绑定为你的专属歌单。每天会从里面抽最多 22 首歌，各自藏在一张大阿卡纳牌背后。你只看得到牌，看不到歌。',
    tarot_empty_pl: '「{x}」里还没有歌。先在选歌抽屉里刷新或往里加歌，牌就会出现。',
    tarot_today: '今天从「{x}」抽了 {n} 张牌', tarot_howto: '把喜欢的牌拖到下面的场景上，今天这个场景就放牌背后的歌（也可以点一下牌，再点场景）。是哪首歌，放出来才知道。每天早上 7 点重新抽牌。',
    tarot_howto_flip: '今天的牌背面朝上发好了：点一下翻开一张，或者点右边“全部翻开”。翻开后把喜欢的牌拖到下面的场景上，今天这个场景就放牌背后的歌。是哪首歌，放出来才知道。', tarot_flip_all: '全部翻开',
    tarot_scenes: '放到哪个场景', tarot_drop: '把牌拖到这里', tarot_remove: '拿下这张牌', tarot_set: '【{s}】今天由「{x}」决定',
    tarot_badge: '塔罗', tarot_today_only: '仅今天', tarot_drawer: '今天由塔罗牌「{x}」决定；在“今日塔罗”里拿下这张牌后，这里的选择才生效',
    tarot_card_tip: '背后藏着一首歌。拖到场景上，放出来才知道是哪首', tarot_revealed_tip: '已揭晓：{x}'},
  en: {tarot_title: 'Daily Tarot', tarot_bind: 'Tarot playlist', tarot_none: '— none —', tarot_unsynced: 'not synced',
    tarot_intro: 'Bind one playlist as your tarot playlist. Every day up to 22 of its songs are drawn, each hidden behind a Major Arcana card. You see the cards, not the songs.',
    tarot_empty_pl: '"{x}" has no songs yet. Refresh it or add songs in the music drawer and the cards will appear.',
    tarot_today: 'Today: {n} cards drawn from "{x}"', tarot_howto: 'Drag a card onto a moment below and that moment plays the hidden song today (or click a card, then a moment). You find out which song when it plays. New cards every day at 7 AM.',
    tarot_howto_flip: "Today's cards are dealt face down: click one to turn it over, or press Turn all over. Then drag a card onto a moment and that moment plays the hidden song today. You find out which song when it plays.", tarot_flip_all: 'Turn all over',
    tarot_scenes: 'Place on a moment', tarot_drop: 'Drop a card here', tarot_remove: 'Take this card off', tarot_set: '[{s}] is decided by {x} today',
    tarot_badge: 'Tarot', tarot_today_only: 'today', tarot_drawer: 'Today this moment follows the tarot card {x}. Take the card off in Daily Tarot for your pick here to apply.',
    tarot_card_tip: 'A song hides behind this card. Drop it on a moment to find out', tarot_revealed_tip: 'Revealed: {x}'},
};
I18N_TAROT.es = Object.assign({}, I18N_TAROT.en, {tarot_title: 'Tarot del día'});
I18N_TAROT.ja = Object.assign({}, I18N_TAROT.en, {tarot_title: '今日のタロット'});
I18N_TAROT.ko = Object.assign({}, I18N_TAROT.en, {tarot_title: '오늘의 타로'});
for (const k in I18N_TAROT) Object.assign(I18N[k], I18N_TAROT[k]);

const I18N_134 = {
  zh: {tarot_cur: '塔罗「{x}」（今天）', tarot_own: '你自己的选择：{x}，明天恢复'},
  en: {tarot_cur: 'Tarot {x} (today)', tarot_own: 'Your own pick: {x}, back tomorrow'},
};
I18N_134.es = I18N_134.ja = I18N_134.ko = I18N_134.en;
for (const k in I18N_134) Object.assign(I18N[k], I18N_134[k]);

const I18N_135 = {
  zh: {dc_chip_on: '战报 · {x}', dc_chip_off: '战报 关', dc_chip_tip: '单击：开 / 关 Discord 战报　双击：选择发到哪个频道',
    dc_need_hook: '先在这里添加一个 Discord 频道的 Webhook', dc_toggled_on: 'Discord 战报已开启', dc_toggled_off: 'Discord 战报已关闭',
    dc_pick: '战报发到', dc_pick_off: '不发送', dc_pick_manage: '管理频道…', dc_target_set: '战报会发到「{x}」',
    dc_hooks: 'Discord 频道', dc_hooks_d: '可以加多个，★ 是默认发送的频道。平时在顶栏“战报”上双击就能切换。',
    dc_hooks_none: '还没有添加频道', dc_hook_add: '添加频道', dc_hook_new: '频道 {n}', dc_hook_name: '名字', dc_hook_default: '设为默认',
    dc_report: '每局结束后发战报到 Discord（顶栏“战报”可以随时开关）',
    dc_guide_4: '可以重复上面几步，给不同的服务器各加一个，起好名字方便区分。',
    dc_perm: '右键频道看不到“编辑频道”？说明你在这个服务器没有“管理 Webhook”权限。请服务器管理员按上面步骤建一个 Webhook，把链接发给你就行。Discord 只允许通过 Webhook 或机器人往频道发消息，所以必须有一个 Webhook。'},
  en: {dc_chip_on: 'Report · {x}', dc_chip_off: 'Report off', dc_chip_tip: 'Click: turn Discord reports on / off   Double-click: choose the channel',
    dc_need_hook: 'Add a Discord channel webhook here first', dc_toggled_on: 'Discord reports on', dc_toggled_off: 'Discord reports off',
    dc_pick: 'Send reports to', dc_pick_off: "Don't send", dc_pick_manage: 'Manage channels…', dc_target_set: 'Reports will go to "{x}"',
    dc_hooks: 'Discord channels', dc_hooks_d: 'Add as many as you like. ★ marks the default. Double-click "Report" in the top bar to switch.',
    dc_hooks_none: 'No channels yet', dc_hook_add: 'Add channel', dc_hook_new: 'Channel {n}', dc_hook_name: 'Name', dc_hook_default: 'Make default',
    dc_report: 'Post a report to Discord after every game (toggle any time with "Report" in the top bar)',
    dc_guide_4: 'Repeat for each server you play with and give each one a name.',
    dc_perm: "No \"Edit Channel\" when you right-click? You don't have the Manage Webhooks permission on that server. Ask a server admin to create a webhook and send you the URL. Discord only lets apps post through a webhook or a bot, so a webhook is required."},
};
I18N_135.es = I18N_135.ja = I18N_135.ko = I18N_135.en;
for (const k in I18N_135) Object.assign(I18N[k], I18N_135[k]);

const I18N_136 = {
  zh: {sec_report: '战报 / 小窗', secsub_report: '对局中的透明小窗，赛后战报发到 Discord',
    ov_on: '对局中显示透明小窗', ov_on_d: '进入对局后自动出现，实时估算你自己的承伤和治疗，还有 KDA、参团率、补刀。官方接口在对局中不提供伤害数据，所以小窗不显示输出，精确的三项数据看赛后战报。',
    ov_click: '鼠标穿透', ov_click_d: '打开后点到小窗上的操作会直接给游戏，小窗就拖不动了；想挪位置时先关掉。',
    ov_opacity: '小窗不透明度', ov_opacity_d: '越往左越透明。',
    ov_pos: '调整位置', ov_pos_d: '先显示 20 秒小窗，用鼠标拖到想要的位置，会自动记住。Windows 上游戏要设成“无边框”或“窗口”模式，小窗才能盖在游戏上面。',
    ov_preview: '显示小窗', ov_preview_ok: '小窗已显示 20 秒，拖到合适的位置就行', ov_preview_bad: '小窗打不开（需要 Seamstress 自己的窗口，不支持浏览器模式）'},
  en: {sec_report: 'Report / Overlay', secsub_report: 'In-game overlay and post-game reports to Discord',
    ov_on: 'Show the overlay in game', ov_on_d: "Appears when the game starts with live estimates of your damage taken and healing, plus KDA, kill participation and CS. Riot's in-game API has no damage numbers, so the overlay can't show damage dealt; the post-game report has the exact numbers.",
    ov_click: 'Click-through', ov_click_d: 'Clicks on the overlay go to the game, and the overlay can no longer be dragged. Turn this off to move it.',
    ov_opacity: 'Overlay opacity', ov_opacity_d: 'Further left is more transparent.',
    ov_pos: 'Position', ov_pos_d: 'Shows the overlay for 20 seconds so you can drag it into place; the position is remembered. On Windows the game must use Borderless or Windowed mode for the overlay to appear on top.',
    ov_preview: 'Show overlay', ov_preview_ok: 'Overlay shown for 20 seconds. Drag it where you want it.', ov_preview_bad: "Couldn't open the overlay (needs Seamstress's own window, not browser mode)"},
};
I18N_136.es = I18N_136.ja = I18N_136.ko = I18N_136.en;
for (const k in I18N_136) Object.assign(I18N[k], I18N_136[k]);
const I18N_137 = {
  zh: {tarot_deal: '一键分配', tarot_clear: '全部卸下', tarot_dealt: '给 {n} 个场景随机发了牌',
    tarot_dealt_short: '给 {n} 个场景发了牌，牌不够了，还有 {m} 个场景照旧放原来的音乐', tarot_cleared: '已卸下全部塔罗牌，各场景恢复原来的音乐'},
  en: {tarot_deal: 'Deal to the rest', tarot_clear: 'Take all off', tarot_dealt: 'Dealt cards to {n} moments',
    tarot_dealt_short: 'Dealt cards to {n} moments. Out of cards: {m} moments keep their usual music', tarot_cleared: 'All cards taken off. Moments play their usual music again'},
};
I18N_137.es = I18N_137.ja = I18N_137.ko = I18N_137.en;
for (const k in I18N_137) Object.assign(I18N[k], I18N_137[k]);
const I18N_138 = {
  zh: {music_folder_d: '放本地音乐的地方：每个场景一个子文件夹，里面的歌会优先播放。', sec_update: '更新 / 关于', about_title: '关于 Seamstress', about_d: 'Seamstress {v}：给英雄联盟的关键时刻配乐，附带赛后战报、名人堂和每日塔罗。',
    about_tarot: '塔罗牌面：Rider–Waite–Smith 塔罗（1909，Pamela Colman Smith 绘），公有领域。',
    tarot_intro: '选一个歌单绑定为你的专属歌单。每天会从里面抽最多 22 首歌，各自藏在一张大阿卡纳牌背后；歌单够大时，每多 14 首再加一组小阿卡纳花色（权杖、圣杯、宝剑、星币，最多 56 张）。你只看得到牌，看不到歌。',
    tarot_major: '大阿卡纳', tarot_suit_short: '整组 ×14', tarot_suit_all: '{x} · 整组', tarot_suit_hint: '最前面的整组可以当临时歌单放到场景上（14 首随机放），也可以单独抽一张放到别的场景',
    tarot_suit_tip: '整组花色：拖到场景上，这个场景今天就在这 14 首里随机放（被单独抽走的牌除外）'},
  en: {music_folder_d: 'Where local music lives: one subfolder per moment, and songs there play first.', sec_update: 'Updates / About', about_title: 'About Seamstress', about_d: 'Seamstress {v}: music for the big moments in League of Legends, with post-game reports, a Hall of Fame and a daily tarot.',
    about_tarot: 'Tarot art: the Rider–Waite–Smith deck (1909, illustrated by Pamela Colman Smith), public domain.',
    tarot_intro: 'Pick a playlist as your own. Each day up to 22 songs are drawn from it, each hidden behind a Major Arcana card. Bigger playlists also get Minor Arcana suits, one for every 14 extra songs (Wands, Cups, Swords, Pentacles, up to 56 cards). You see the cards, not the songs.',
    tarot_major: 'Major Arcana', tarot_suit_short: 'Whole suit', tarot_suit_all: 'All {x}', tarot_suit_hint: 'Drag the whole suit onto a moment as a temporary playlist of 14 songs, or pull out a single card for another moment',
    tarot_suit_tip: 'Whole suit: drop it on a moment and it shuffles these 14 songs today (except cards you pulled out for other moments)'},
};
I18N_138.es = I18N_138.ja = I18N_138.ko = I18N_138.en;
for (const k in I18N_138) Object.assign(I18N[k], I18N_138[k]);
const I18N_139 = {
  zh: {resume_play: '继续', tarot_card_tip: '背后藏着一首歌，拖到场景上，放出来才知道是哪首'},
  en: {resume_play: 'Resume'}, es: {resume_play: 'Reanudar'}, ja: {resume_play: '再開'}, ko: {resume_play: '계속'},
};
for (const k in I18N_139) Object.assign(I18N[k], I18N_139[k]);
// ---------- 塔罗牌义（正位，一句话；悬停时显示） ----------
const TAROT_MEANING = {
  zh: {
    major: [
      '新的开始，带着好奇与勇气踏出第一步，不怕未知。', '意志与创造力，手里的资源足够，把想法变成现实。', '直觉与内在智慧，安静下来，答案已经在心里。',
      '丰盛与滋养，创造力和生活都在开花结果。', '秩序与掌控，用规则和决断建立稳固的局面。', '传统与指引，向经验和信念寻求方向。',
      '爱与抉择，心意相通，也意味着要做出真心的选择。', '意志与胜利，驾驭相反的力量，一往无前。', '温柔的力量，以耐心和勇气驯服内心的野兽。',
      '独处与内省，提灯独行，在沉静中找到真相。', '命运的转折，好运来临，顺势而为。', '公正与因果，诚实面对，得到应有的结果。',
      '换个角度，暂停与臣服，牺牲带来新的领悟。', '结束与蜕变，旧的落幕，新的才能开始。', '平衡与节制，调和两端，耐心找到中道。',
      '欲望与束缚，看清让你上瘾的东西，锁链其实可以解开。', '突变与觉醒，旧结构崩塌，真相猛然显现。', '希望与疗愈，乌云散去，星光指路。',
      '幻象与不安，看不清的路要靠直觉慢慢走。', '成功与喜悦，阳光普照，一切明朗温暖。', '觉醒与重生，听见召唤，为过去做个了结。',
      '圆满与完成，一个循环漂亮地画上句号。'],
    minor: [
      // 权杖：行动、热情、灵感
      '新的灵感与冲劲，点燃一件事的开始。', '规划与远眺，握着世界，决定下一步往哪走。', '展望与扩张，船已出航，静待回报。',
      '庆祝与安定，值得欢聚的阶段性成功。', '竞争与摩擦，各执一词的混战，也是切磋。', '凯旋与认可，众人簇拥的胜利时刻。',
      '坚守立场，以一敌多也不退让。', '迅速推进，消息与行动飞快到来。', '坚韧与戒备，伤痕累累仍守住最后一道防线。',
      '重担在身，责任太多，需要学会放下。', '热情的探索者，带来好消息与新点子。', '冒险与冲动，骑上马就出发。',
      '自信与魅力，热情而有感染力。', '远见与领导，用热情带领众人。'],
    _cups: [
      '情感涌现，新的爱、友谊或灵感满溢。', '彼此吸引，心意相通的结合。', '友谊与庆祝，和伙伴一起举杯。',
      '倦怠与沉思，眼前的好意被忽略了。', '失落与遗憾，别只盯着打翻的杯子，还有两杯立着。', '怀旧与纯真，美好的回忆与童心。',
      '幻想与选择，诱惑很多，要分清哪个是真的。', '离开与寻找，放下不再满足你的东西。', '心愿达成，满足与自在。',
      '家庭和谐，情感上的圆满与幸福。', '温柔的讯息，敏感、好奇、充满想象。', '浪漫与追求，带着心意前来的骑士。',
      '同理与关怀，温柔而直觉敏锐。', '情绪成熟，平静地掌控内心的波澜。'],
    _swords: [
      '清晰与突破，一刀斩断迷雾，看见真相。', '僵持与回避，蒙着眼不愿做决定。', '心碎与悲伤，痛苦但真实的领悟。',
      '休息与恢复，暂停一下，养精蓄锐。', '赢了却失去，争执过后的空虚。', '过渡与离开，驶向更平静的水域。',
      '策略与隐秘，聪明的行动，也要小心算计。', '受困与自我限制，束缚其实没有看上去那么紧。', '焦虑与失眠，担心往往比现实更可怕。',
      '谷底与终结，最糟的已经过去，天亮了。', '好奇与警觉，求知欲旺盛的观察者。', '果断与冲锋，快速而直接的行动。',
      '独立与清醒，理性、直率、看得透。', '权威与理智，以公正和逻辑做判断。'],
    _pentacles: [
      '新的机会，一份实在的礼物或财运的开端。', '平衡与变通，同时抛着两个球也能稳住。', '合作与技艺，用专业和团队把事情做好。',
      '守护与保守，抓得太紧也会失去流动。', '困难与匮乏，寒冬里别忘了身旁亮着灯的门。', '慷慨与分享，给予与接受达成平衡。',
      '耐心与等待，播下的种子需要时间成长。', '专注与精进，一锤一锤磨练手艺。', '独立与富足，靠自己赢来的安逸。',
      '传承与稳固，家族、财富与长久的根基。', '踏实的学习者，带着新机会出现。', '勤勉与可靠，稳扎稳打地前进。',
      '务实与照顾，把生活打理得温暖富足。', '成功与稳定，事业与财富的掌控者。'],
    suits: ['权杖：火元素，代表行动、热情与灵感。', '圣杯：水元素，代表情感、关系与直觉。',
            '宝剑：风元素，代表思想、冲突与真相。', '星币：土元素，代表物质、工作与成长。'],
  },
  en: {
    major: [
      'New beginnings; a leap of faith into the unknown.', 'Willpower and skill; you have what you need to make it real.', 'Intuition and inner knowing; the answer is already within.',
      'Abundance and nurture; creativity in full bloom.', 'Structure and authority; build something solid.', 'Tradition and guidance; lean on wisdom and belief.',
      'Love and choice; a true connection, and a choice from the heart.', 'Willpower and victory; drive forward with focus.', 'Gentle strength; courage and patience tame the beast.',
      'Solitude and reflection; carry your own light.', 'A turn of fate; luck changes, go with it.', 'Fairness and truth; what you sow, you reap.',
      'A new perspective; pause, surrender and see things differently.', 'Endings and transformation; one door closes so another opens.', 'Balance and moderation; find the middle way.',
      'Temptation and bondage; the chains are looser than they seem.', 'Sudden upheaval; old structures fall and truth is revealed.', 'Hope and healing; the stars light the way.',
      'Illusion and uncertainty; trust your instincts in the dark.', 'Joy and success; everything is bright and warm.', 'Awakening and renewal; answer the call.',
      'Completion; a cycle beautifully closed.'],
    minor: [
      'A spark of inspiration; something new begins.', 'Planning ahead; choosing which way to go.', 'Expansion; your ships are out, results are coming.',
      'Celebration and stability; a milestone worth sharing.', 'Competition and friction; a scrappy contest.', 'Victory and recognition; the crowd cheers.',
      'Standing your ground against the odds.', 'Swift action; things move fast.', 'Resilience; wounded but holding the line.',
      'Burden; too much to carry, learn to let go.', 'An eager explorer bringing good news.', 'Adventure and impulse; off you go.',
      'Confidence and warmth; magnetic energy.', 'Vision and leadership; lead with passion.'],
    _cups: [
      'Overflowing emotion; new love or inspiration.', 'Mutual attraction; a true partnership.', 'Friendship and celebration; raise a glass.',
      'Apathy; an offer is being overlooked.', 'Loss and regret; two cups still stand.', 'Nostalgia and innocence; sweet memories.',
      'Fantasy and choices; tell dreams from reality.', 'Walking away to seek something deeper.', 'Wishes fulfilled; contentment.',
      'Harmony and family; emotional fulfilment.', 'A gentle message; sensitive and imaginative.', 'Romance; a knight bearing heartfelt offers.',
      'Compassion and intuition.', 'Emotional mastery; calm amid the waves.'],
    _swords: [
      'Clarity and breakthrough; cut through the fog.', 'Stalemate; avoiding a hard decision.', 'Heartbreak; painful but honest truth.',
      'Rest and recovery; recharge before the next battle.', 'A hollow victory after conflict.', 'Transition; moving toward calmer waters.',
      'Strategy and stealth; clever, but careful.', 'Feeling trapped; the bonds are self-imposed.', 'Anxiety; worry is worse than reality.',
      'Rock bottom; the worst is over, dawn is coming.', 'Curiosity and vigilance.', 'Decisive charge; fast and direct.',
      'Independence and clear thinking.', 'Authority and reason; judge fairly.'],
    _pentacles: [
      'A new opportunity; a tangible gift.', 'Balance and adaptability; juggling it all.', 'Teamwork and craft; skilled collaboration.',
      'Holding on; security, or holding too tight.', 'Hardship; help is closer than it seems.', 'Generosity; giving and receiving.',
      'Patience; seeds take time to grow.', 'Diligence; mastering a craft.', 'Self-made comfort and independence.',
      'Legacy and lasting wealth.', 'A grounded student with a new opportunity.', 'Hard work and reliability.',
      'Practical care; a warm, abundant home.', 'Success and stability; master of the material world.'],
    suits: ['Wands: fire; action, passion, inspiration.', 'Cups: water; emotion, relationships, intuition.',
            'Swords: air; thought, conflict, truth.', 'Pentacles: earth; work, money, growth.'],
  },
};
for (const l of ['zh', 'en']) { const m = TAROT_MEANING[l]; m.minor = [...m.minor, ...m._cups, ...m._swords, ...m._pentacles]; }
const I18N_140 = {
  zh: {six_kda: 'KDA', six_dmg: '输出', six_tank: '承伤', six_farm: '发育', six_cc: '控制', six_vision: '视野', six_survive: '存活'},
  en: {six_kda: 'KDA', six_dmg: 'Damage', six_tank: 'Tank', six_farm: 'Farm', six_cc: 'CC', six_vision: 'Vision', six_survive: 'Survival'},
};
I18N_140.es = I18N_140.ja = I18N_140.ko = I18N_140.en;
for (const k in I18N_140) Object.assign(I18N[k], I18N_140[k]);
// 2.0.2 我的预设（H.1）：P9 的临时设置控件（Programmer，gate P9 偏离）；U8 换成正式设计时可改文案
const I18N_P9 = {
  zh: {preset_title: '我的预设', preset_d: '把现在的配乐与规则设置存下来，之后一键回退。不包含语言、播放器、Discord Webhook、中转地址。',
       preset_save: '保存为我的预设', preset_name_q: '预设名字（最多 20 字）', preset_default: '我的预设',
       preset_same_q: '已经有叫「{x}」的预设了，用现在的设置覆盖它？', preset_saved: '已保存为我的预设',
       preset_apply: '回退到此预设', preset_apply_q: '回退到「{x}」？与现在不同的有 {n} 项。（5 分钟内可以撤销）',
       preset_applied: '已回退到预设', preset_applied_skip: '已回退，{n} 首歌 / 歌单已不在歌曲库，保留现在的选择',
       preset_overwrite: '用当前设置覆盖', preset_overwrite_q: '用现在的设置覆盖「{x}」？', preset_delete_q: '删除预设「{x}」？',
       preset_undo: '撤销回退', preset_undone: '已撤销', preset_diff_n: '与当前不同 {n} 项', preset_same: '与当前相同',
       preset_full: '最多 5 个预设，先删掉一个吧', preset_bad_name: '名字不能为空，也不能超过 20 字', preset_unknown: '这个预设已经不在了，或撤销已过期'},
  en: {preset_title: 'My presets', preset_d: 'Save your current music and rule settings, then roll back to them in one click. Language, player, Discord webhooks and the relay URL are not included.',
       preset_save: 'Save as my preset', preset_name_q: 'Preset name (up to 20 characters)', preset_default: 'My preset',
       preset_same_q: 'A preset called "{x}" already exists. Overwrite it with your current settings?', preset_saved: 'Saved as a preset',
       preset_apply: 'Roll back to this preset', preset_apply_q: 'Roll back to "{x}"? {n} settings differ from now. (You can undo within 5 minutes.)',
       preset_applied: 'Rolled back to the preset', preset_applied_skip: 'Rolled back. {n} songs / playlists are no longer in your library, so those keep their current choice',
       preset_overwrite: 'Overwrite with current', preset_overwrite_q: 'Overwrite "{x}" with your current settings?', preset_delete_q: 'Delete the preset "{x}"?',
       preset_undo: 'Undo roll back', preset_undone: 'Undone', preset_diff_n: '{n} differences from now', preset_same: 'Same as now',
       preset_full: 'You can keep up to 5 presets. Delete one first.', preset_bad_name: 'The name must be 1 to 20 characters', preset_unknown: 'That preset is gone, or the undo has expired'},
};
for (const k in I18N_P9) Object.assign(I18N[k], I18N_P9[k]);
