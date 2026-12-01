import sqlite3
import os
from datetime import datetime, timedelta
from kivy.app import App
from kivy.core.window import Window
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.textinput import TextInput
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.switch import Switch
from kivy.uix.spinner import Spinner
from kivy.clock import Clock
from kivy.graphics import Color, RoundedRectangle, Line
from plyer import notification

# --- ИМПОРТЫ ДЛЯ ANDROID (С ЗАЩИТОЙ ДЛЯ WINDOWS) ---
try:
    from jnius import autoclass
    from android import mActivity
    from android.runnable import run_on_ui_thread
    from android.permissions import request_permissions, Permission
    ANDROID = True
except ImportError:
    ANDROID = False
    # Заглушки для ПК, чтобы программа не закрывалась
    def run_on_ui_thread(func):
        def wrapper(*args, **kwargs):
            return func(*args, **kwargs)
        return wrapper
    def request_permissions(*args, **kwargs):
        pass
    class Permission:
        SYSTEM_ALERT_WINDOW = "SYSTEM_ALERT_WINDOW"

BG_COLOR = (0.08, 0.09, 0.12, 1)
TEXT_COLOR = (0.95, 0.95, 0.95, 1)
BTN_PRIMARY = (0.18, 0.65, 0.35, 1)
BTN_SECONDARY = (0.25, 0.35, 0.55, 1)
BTN_NEUTRAL = (0.25, 0.25, 0.25, 1)
BTN_WARNING = (0.6, 0.3, 0.1, 1)
BTN_DANGER = (0.7, 0.2, 0.2, 1)
INPUT_BG = (0.2, 0.2, 0.25, 1)
GRAPH_COLOR = (0.3, 0.7, 1, 1)

Window.clearcolor = BG_COLOR

# --- НАТИВНЫЙ ANDROID ОВЕРЛЕЙ (БЛОКИРОВКА) ---
overlay_view = None
window_manager = None

@run_on_ui_thread
def show_android_overlay(minutes):
    global overlay_view, window_manager
    if not ANDROID: return
    if overlay_view is not None: return
    
    try:
        Context = autoclass('android.content.Context')
        WindowManager = autoclass('android.view.WindowManager')
        WindowManagerLayoutParams = autoclass('android.view.WindowManager$LayoutParams')
        Gravity = autoclass('android.view.Gravity')
        Color = autoclass('android.graphics.Color')
        TextView = autoclass('android.widget.TextView')
        BuildVersion = autoclass('android.os.Build$VERSION')

        window_manager = mActivity.getSystemService(Context.WINDOW_SERVICE)
        overlay_view = TextView(mActivity)
        overlay_view.setText(f"ТЕЛЕФОН ЗАБЛОКИРОВАН\n\nОсталось: {minutes} мин.\n\nПриложение FocusKeeper")
        overlay_view.setTextColor(Color.WHITE)
        overlay_view.setBackgroundColor(Color.BLACK)
        overlay_view.setTextSize(24.0)
        overlay_view.setGravity(Gravity.CENTER)

        if BuildVersion.SDK_INT >= 26:
            window_type = WindowManagerLayoutParams.TYPE_APPLICATION_OVERLAY
        else:
            window_type = WindowManagerLayoutParams.TYPE_PHONE

        params = WindowManagerLayoutParams(
            WindowManagerLayoutParams.MATCH_PARENT,
            WindowManagerLayoutParams.MATCH_PARENT,
            window_type,
            WindowManagerLayoutParams.FLAG_NOT_FOCUSABLE | WindowManagerLayoutParams.FLAG_NOT_TOUCH_MODAL | WindowManagerLayoutParams.FLAG_LAYOUT_IN_SCREEN,
            -3
        )
        params.gravity = Gravity.TOP | Gravity.LEFT
        window_manager.addView(overlay_view, params)
    except Exception as e:
        print("Overlay error:", e)

@run_on_ui_thread
def hide_android_overlay():
    global overlay_view, window_manager
    if not ANDROID: return
    if overlay_view is not None:
        try:
            window_manager.removeView(overlay_view)
            overlay_view = None
        except Exception as e:
            print("Remove overlay error:", e)


# --- UI КОМПОНЕНТЫ ---
class ModernButton(Button):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.background_normal = ''
        self.background_down = ''
        self.background_color = (0, 0, 0, 0)
        self.bold = True
        self.bind(pos=self.update_canvas, size=self.update_canvas)

    def update_canvas(self, *args):
        self.canvas.before.clear()
        with self.canvas.before:
            Color(*self.bg_color)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[10])

    @property
    def bg_color(self):
        return getattr(self, '_bg_color', (0.2, 0.2, 0.2, 1))

    @bg_color.setter
    def bg_color(self, value):
        self._bg_color = value
        self.update_canvas()

class SimpleBarGraph(BoxLayout):
    def __init__(self, data, **kwargs):
        super().__init__(**kwargs)
        self.data = data
        self.bind(pos=self.update_canvas, size=self.update_canvas)

    def update_canvas(self, *args):
        self.canvas.clear()
        self.clear_widgets()
        if not self.data: return
        padding = 30
        bar_width = (self.width - padding * 2) / len(self.data) * 0.6
        spacing = (self.width - padding * 2) / len(self.data) * 0.4
        max_val = max([d[1] for d in self.data]) if max([d[1] for d in self.data]) > 0 else 1
        with self.canvas:
            Color(0.3, 0.3, 0.3, 1)
            Line(points=[padding, padding, self.width - padding, padding], width=1.2)
            Line(points=[padding, padding, padding, self.height - padding], width=1.2)
            for i, (date_str, minutes) in enumerate(self.data):
                h = (minutes / max_val) * (self.height - padding * 2)
                x = padding + i * (bar_width + spacing)
                y = padding
                Color(*GRAPH_COLOR)
                RoundedRectangle(pos=(x, y), size=(bar_width, h), radius=[5, 5, 0, 0])
                lbl = Label(text=date_str, font_size='10sp', color=(0.6,0.6,0.6,1), size=(bar_width, 20), pos=(x, y - 20))
                self.add_widget(lbl)
                if minutes > 0:
                    val_lbl = Label(text=str(minutes), font_size='12sp', color=(1,1,1,1), size=(bar_width, 20), pos=(x, y + h + 5))
                    self.add_widget(val_lbl)

# --- БАЗА ДАННЫХ ---
class Database:
    def __init__(self, db_path):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.cursor = self.conn.cursor()
        self.create_tables()

    def create_tables(self):
        self.cursor.executescript('''
            CREATE TABLE IF NOT EXISTS sessions (id INTEGER PRIMARY KEY AUTOINCREMENT, start_time TEXT, end_time TEXT, duration_minutes INTEGER, is_blurred INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS reminders (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, description TEXT, reminder_type TEXT, target_date TEXT, target_time TEXT, is_active INTEGER DEFAULT 1);
            CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY AUTOINCREMENT, setting_name TEXT UNIQUE, setting_value TEXT);
        ''')
        self.cursor.execute("INSERT OR IGNORE INTO settings (setting_name, setting_value) VALUES ('gray_scale', 'off')")
        self.cursor.execute("INSERT OR IGNORE INTO settings (setting_name, setting_value) VALUES ('block_time', '0')")
        self.conn.commit()

    def clear_all_data(self):
        self.cursor.executescript("DELETE FROM sessions; DELETE FROM reminders; DELETE FROM notes;")
        self.conn.commit()

    def add_reminder(self, title, r_type, date, time):
        self.cursor.execute("INSERT INTO reminders (title, description, reminder_type, target_date, target_time) VALUES (?,?,?,?,?)", (title, '', r_type, date, time))
        self.conn.commit()

    def get_active_reminders(self):
        self.cursor.execute("SELECT * FROM reminders WHERE is_active=1")
        return self.cursor.fetchall()

    def delete_reminder(self, rem_id):
        self.cursor.execute("UPDATE reminders SET is_active=0 WHERE id=?", (rem_id,))
        self.conn.commit()

    def add_note(self, content):
        self.cursor.execute("INSERT INTO notes (content) VALUES (?)", (content,))
        self.conn.commit()

    def get_all_notes(self):
        self.cursor.execute("SELECT id, content, created_at FROM notes ORDER BY id DESC")
        return self.cursor.fetchall()

    def delete_note(self, note_id):
        self.cursor.execute("DELETE FROM notes WHERE id=?", (note_id,))
        self.conn.commit()

    def get_setting(self, name):
        self.cursor.execute("SELECT setting_value FROM settings WHERE setting_name=?", (name,))
        result = self.cursor.fetchone()
        return result[0] if result else None

    def set_setting(self, name, value):
        self.cursor.execute("UPDATE settings SET setting_value=? WHERE setting_name=?", (value, name))
        self.conn.commit()

    def get_today_total(self):
        today = datetime.now().strftime('%Y-%m-%d')
        self.cursor.execute("SELECT SUM(duration_minutes) FROM sessions WHERE start_time LIKE ?", (today + '%',))
        result = self.cursor.fetchone()[0]
        return result if result else 0

    def get_weekly_stats(self):
        stats = []
        for i in range(6, -1, -1):
            day = datetime.now() - timedelta(days=i)
            day_str = day.strftime('%Y-%m-%d')
            short_day = day.strftime('%d.%m')
            self.cursor.execute("SELECT SUM(duration_minutes) FROM sessions WHERE start_time LIKE ?", (day_str + '%',))
            res = self.cursor.fetchone()[0]
            stats.append((short_day, res if res else 0))
        return stats

# --- ГЛАВНЫЙ ЭКРАН ---
class FocusApp(BoxLayout):
    def __init__(self, db_path, **kwargs):
        super().__init__(orientation='vertical', **kwargs)
        self.db = Database(db_path)
        self.timer_running = False
        self.end_time = None
        self.total_seconds = 0
        self.blur_active = False
        self.session_start = None
        self.timer_hidden = False
        self.is_pomodoro = False
        
        self.padding = [15, 20, 15, 10]
        self.spacing = 15
        self.current_tab = 'stats'

        self.timer_label = Label(text='00:00', font_size='85sp', color=(0.2, 0.8, 0.2, 1), size_hint_y=0.35, bold=True)
        self.add_widget(self.timer_label)

        self.stats_label = Label(text=f'Сегодня в телефоне: {self.db.get_today_total()} мин', font_size='18sp', color=(0.7, 0.7, 0.7, 1), size_hint_y=0.05)
        self.add_widget(self.stats_label)

        control_box = BoxLayout(size_hint_y=0.12, spacing=5)
        self.start_btn = ModernButton(text='СТАРТ', font_size='14sp')
        self.start_btn.bg_color = BTN_PRIMARY
        self.start_btn.bind(on_press=self.start_timer)
        control_box.add_widget(self.start_btn)

        self.pomo_btn = ModernButton(text='ФОКУС (25м)', font_size='12sp')
        self.pomo_btn.bg_color = BTN_WARNING
        self.pomo_btn.bind(on_press=self.start_pomodoro)
        control_box.add_widget(self.pomo_btn)

        self.hide_btn = ModernButton(text='СКРЫТЬ', font_size='12sp')
        self.hide_btn.bg_color = BTN_NEUTRAL
        self.hide_btn.bind(on_press=self.toggle_hide)
        control_box.add_widget(self.hide_btn)
        self.add_widget(control_box)

        nav_box = BoxLayout(size_hint_y=0.08, spacing=5)
        nav_buttons = [('Стата', self.show_stats), ('Теория', self.show_theory), ('Напом.', self.show_reminders), ('Заметки', self.show_notes), ('Настройки', self.show_settings)]
        for text, func in nav_buttons:
            btn = ModernButton(text=text, font_size='12sp')
            btn.bg_color = (0.15, 0.15, 0.2, 1)
            btn.bind(on_press=func)
            nav_box.add_widget(btn)
        self.add_widget(nav_box)

        self.content = BoxLayout(orientation='vertical', spacing=10, padding=[0, 10, 0, 0])
        self.add_widget(self.content)

        self.show_stats(None)
        Clock.schedule_interval(self.check_reminders, 60)

    def start_timer(self, instance):
        if self.timer_running:
            self.stop_timer()
        else:
            self.is_pomodoro = False
            self.timer_running = True
            self.session_start = datetime.now()
            self.total_seconds = 0
            self.end_time = None
            self.start_btn.text = 'СТОП'
            self.start_btn.bg_color = (0.7, 0.2, 0.2, 1)
            self.update_timer_display()
            Clock.schedule_interval(self.update_timer_display, 1)

    def start_pomodoro(self, instance):
        if self.timer_running:
            self.stop_timer()
        else:
            self.is_pomodoro = True
            self.timer_running = True
            self.session_start = datetime.now()
            self.total_seconds = 25 * 60
            self.end_time = datetime.now() + timedelta(seconds=self.total_seconds)
            self.pomo_btn.text = 'ОТМЕНА'
            self.pomo_btn.bg_color = (0.7, 0.2, 0.2, 1)
            self.start_btn.text = 'СТАРТ'
            self.start_btn.bg_color = BTN_PRIMARY
            self.timer_label.color = (1, 0.5, 0, 1)
            self.update_timer_display()
            Clock.schedule_interval(self.update_timer_display, 1)

    def stop_timer(self):
        self.timer_running = False
        Clock.unschedule(self.update_timer_display)
        self.start_btn.text = 'СТАРТ'
        self.start_btn.bg_color = BTN_PRIMARY
        self.pomo_btn.text = 'ФОКУС (25м)'
        self.pomo_btn.bg_color = BTN_WARNING

        if self.session_start:
            duration = (datetime.now() - self.session_start).total_seconds()
            if duration >= 10: 
                self.db.cursor.execute(
                    "INSERT INTO sessions (start_time, end_time, duration_minutes, is_blurred) VALUES (?, ?, ?, ?)",
                    (self.session_start.strftime('%Y-%m-%d %H:%M:%S'), datetime.now().strftime('%Y-%m-%d %H:%M:%S'), round(duration / 60), 1 if self.blur_active else 0)
                )
                self.db.conn.commit()
                self.stats_label.text = f'Сегодня в телефоне: {self.db.get_today_total()} мин'
                if self.current_tab == 'stats':
                    self.show_stats(None)

        self.session_start = None
        self.timer_hidden = False
        self.hide_btn.text = 'СКРЫТЬ'
        self.timer_label.text = '00:00'
        self.timer_label.color = (0.2, 0.8, 0.2, 1)
        self.is_pomodoro = False

    def update_timer_display(self, dt=None):
        if not self.timer_running or self.timer_hidden:
            return
        now = datetime.now()
        if self.is_pomodoro and self.end_time:
            remaining = (self.end_time - now).total_seconds()
            if remaining <= 0:
                self.finish_pomodoro()
                return
            minutes = int(remaining // 60)
            secs = int(remaining % 60)
            self.timer_label.text = f'{minutes:02d}:{secs:02d}'
        else:
            elapsed = (now - self.session_start).total_seconds()
            minutes = int(elapsed // 60)
            secs = int(elapsed % 60)
            if not self.blur_active and minutes > 0 and minutes % 15 == 0:
                self.timer_label.color = (1, 0.5, 0, 1)
                self.timer_label.font_size = '95sp'
                Clock.schedule_once(lambda dt: setattr(self.timer_label, 'font_size', '85sp'), 0.5)
            elif not self.blur_active:
                self.timer_label.color = (0.2, 0.8, 0.2, 1)
                self.timer_label.font_size = '85sp'
            self.timer_label.text = f'{minutes:02d}:{secs:02d}'

    def finish_pomodoro(self):
        self.stop_timer()
        content = BoxLayout(orientation='vertical', padding=20, spacing=20)
        content.add_widget(Label(text='ВРЕМЯ ОТДОХНУТЬ!\n\nВы 25 минут были в фокусе.\nОтложите телефон на 5 минут.', color=(1,1,1,1), font_size='20sp', halign='center', bold=True))
        btn = ModernButton(text='Я отдохнул', size_hint_y=0.3)
        btn.bg_color = BTN_PRIMARY
        popup = Popup(title='Помидор завершен', content=content, size_hint=(0.9, 0.6), auto_dismiss=False, background_color=(0.2, 0.6, 0.2, 1))
        btn.bind(on_press=popup.dismiss)
        content.add_widget(btn)
        popup.open()
        try: notification.notify(title='Помидор завершен', message='Пора отдохнуть 5 минут!', timeout=10)
        except: pass

    def toggle_hide(self, instance):
        if not self.timer_hidden:
            self.timer_hidden = True
            self.timer_label.text = '--:--'
            instance.text = 'ПОКАЗАТЬ'
        else:
            self.timer_hidden = False
            instance.text = 'СКРЫТЬ'
            self.update_timer_display()

    def show_stats(self, instance):
        self.current_tab = 'stats'
        self.clear_content()
        layout = BoxLayout(orientation='vertical', spacing=10, padding=10)
        export_btn = ModernButton(text='ЭКСПОРТ ДАННЫХ В ФАЙЛ', size_hint_y=0.1, font_size='14sp')
        export_btn.bg_color = BTN_SECONDARY
        export_btn.bind(on_press=self.export_data)
        layout.add_widget(export_btn)
        layout.add_widget(Label(text='Активность за 7 дней', font_size='20sp', color=TEXT_COLOR, size_hint_y=0.1))
        self.graph = SimpleBarGraph(data=self.db.get_weekly_stats(), size_hint_y=0.6)
        layout.add_widget(self.graph)
        layout.add_widget(Label(text='Если столбцы высокие — вы много сидите в телефоне!', font_size='14sp', color=(0.6,0.6,0.6,1), size_hint_y=0.1))
        self.content.add_widget(layout)

    def export_data(self, instance):
        try:
            filename = "focus_report.txt"
            path = os.path.join(App.get_running_app().user_data_dir, filename)
            with open(path, 'w', encoding='utf-8') as f:
                f.write("=== ОТЧЕТ FOCUSKEEPER ===\n")
                f.write(f"Дата отчета: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n")
                f.write("--- СЕССИИ ЗА 7 ДНЕЙ ---\n")
                for date_str, mins in self.db.get_weekly_stats():
                    f.write(f"{date_str}: {mins} мин\n")
                f.write("\n--- ВАШИ ЗАМЕТКИ ---\n")
                for note in self.db.get_all_notes():
                    f.write(f"[{note[2]}] {note[1]}\n")
            popup = Popup(title='Успех', content=Label(text=f'Файл сохранен в папку приложения:\n{path}', color=(0,0,0,1)), size_hint=(0.8, 0.3))
            popup.open()
        except Exception as e:
            popup = Popup(title='Ошибка', content=Label(text=str(e), color=(0,0,0,1)), size_hint=(0.8, 0.3))
            popup.open()

    def show_theory(self, instance):
        self.current_tab = 'theory'
        self.clear_content()
        scroll = ScrollView()
        theory_layout = BoxLayout(orientation='vertical', size_hint_y=None, padding=10, spacing=15)
        theory_layout.bind(minimum_height=theory_layout.setter('height'))
        theory_text = (
            "[b]Нейроресурс и фокус внимания[/b]\n\n"
            "Наш мозг имеет ограниченный запас энергии. Каждый раз, когда вы открываете телефон, чтобы просто 'проверить ленту', вы тратите этот ресурс.\n\n"
            "[b]В чем проблема?[/b]\nБесцельный скроллинг истощает дофаминовую систему.\n\n"
            "[b]Как использовать приложение?[/b]\n1. Включайте таймер.\n2. Следите за графиком.\n3. Используйте напоминания.\n4. Включайте серый экран.\n5. Работайте по методу Помидора.\n\n"
            "[i]Помните: вы управляете телефоном, а не наоборот.[/i]"
        )
        lbl = Label(text=theory_text, markup=True, font_size='16sp', color=TEXT_COLOR, halign='left', valign='top')
        lbl.bind(width=lambda *x: lbl.setter('text_size')(lbl, (lbl.width, None)))
        theory_layout.add_widget(lbl)
        scroll.add_widget(theory_layout)
        self.content.add_widget(scroll)

    def show_reminders(self, instance):
        self.current_tab = 'reminders'
        self.clear_content()
        layout = BoxLayout(orientation='vertical', spacing=10)
        form = BoxLayout(orientation='vertical', size_hint_y=0.4, spacing=5)
        row1 = BoxLayout(spacing=5, size_hint_y=1)
        self.rem_title = TextInput(hint_text='Что сделать?', multiline=False, font_size='16sp', background_color=INPUT_BG, foreground_color=TEXT_COLOR)
        row1.add_widget(self.rem_title)
        self.rem_type = Spinner(text='Ежедневно', values=['Ежедневно', 'Однократно'], size_hint_x=0.4, background_color=INPUT_BG, color=TEXT_COLOR)
        row1.add_widget(self.rem_type)
        form.add_widget(row1)
        row2 = BoxLayout(spacing=5, size_hint_y=1)
        self.rem_date = TextInput(hint_text='Дата (ГГГГ-ММ-ДД)', text='', multiline=False, font_size='16sp', background_color=INPUT_BG, foreground_color=TEXT_COLOR)
        self.rem_time = TextInput(hint_text='Время (ЧЧ:ММ)', text='12:00', multiline=False, font_size='16sp', background_color=INPUT_BG, foreground_color=TEXT_COLOR)
        row2.add_widget(self.rem_date)
        row2.add_widget(self.rem_time)
        form.add_widget(row2)
        add_btn = ModernButton(text='ДОБАВИТЬ', size_hint_y=1, font_size='14sp')
        add_btn.bg_color = BTN_PRIMARY
        add_btn.bind(on_press=self.add_reminder)
        form.add_widget(add_btn)
        test_btn = ModernButton(text='ПРОВЕРИТЬ СЕЙЧАС', size_hint_y=1, font_size='12sp')
        test_btn.bg_color = BTN_WARNING
        test_btn.bind(on_press=self.test_notification)
        form.add_widget(test_btn)
        layout.add_widget(form)
        scroll = ScrollView(size_hint_y=0.6)
        self.rem_list = BoxLayout(orientation='vertical', size_hint_y=None, spacing=5)
        self.rem_list.bind(minimum_height=self.rem_list.setter('height'))
        scroll.add_widget(self.rem_list)
        layout.add_widget(scroll)
        self.content.add_widget(layout)
        self.refresh_reminders()

    def add_reminder(self, instance):
        if not self.rem_title.text or not self.rem_time.text: return
        r_type = 'daily' if self.rem_type.text == 'Ежедневно' else 'once'
        r_date = self.rem_date.text if r_type == 'once' else None
        self.db.add_reminder(self.rem_title.text, r_type, r_date, self.rem_time.text)
        self.rem_title.text = ''
        self.rem_date.text = ''
        self.refresh_reminders()

    def test_notification(self, instance):
        self.show_popup_notification("Тест", "Уведомления работают!")

    def show_popup_notification(self, title, message):
        content = BoxLayout(orientation='vertical', padding=10, spacing=10)
        content.add_widget(Label(text=message, color=(0,0,0,1), halign='center', font_size='18sp'))
        btn = Button(text='ОК', size_hint_y=0.4, background_color=(0.2,0.6,0.2,1))
        popup = Popup(title=title, content=content, size_hint=(0.8, 0.4), auto_dismiss=False)
        btn.bind(on_press=popup.dismiss)
        content.add_widget(btn)
        popup.open()
        try: notification.notify(title=title, message=message, timeout=5)
        except: pass

    def refresh_reminders(self):
        self.rem_list.clear_widgets()
        for rem in self.db.get_active_reminders():
            type_str = "Каждый день" if rem[3] == 'daily' else f"Один раз ({rem[4]})"
            text = f"{rem[1]}\n{type_str} в {rem[5]}"
            row = BoxLayout(size_hint_y=None, height=70, spacing=5, padding=[5,5,5,5])
            row.add_widget(Label(text=text, font_size='14sp', color=TEXT_COLOR, halign='left'))
            del_btn = ModernButton(text='X', size_hint_x=0.15)
            del_btn.bg_color = BTN_DANGER
            del_btn.bind(on_press=lambda x, rid=rem[0]: self.delete_reminder(rid))
            row.add_widget(del_btn)
            self.rem_list.add_widget(row)

    def delete_reminder(self, rem_id):
        self.db.delete_reminder(rem_id)
        self.refresh_reminders()

    def check_reminders(self, dt):
        now = datetime.now()
        now_time = now.strftime('%H:%M')
        now_date = now.strftime('%Y-%m-%d')
        for rem in self.db.get_active_reminders():
            if rem[5] == now_time and (rem[3] == 'daily' or (rem[3] == 'once' and rem[4] == now_date)):
                self.show_popup_notification('Напоминание!', rem[1])

    def show_notes(self, instance):
        self.current_tab = 'notes'
        self.clear_content()
        layout = BoxLayout(orientation='vertical', spacing=10)
        self.note_input = TextInput(hint_text='Запишите мысль...', multiline=True, font_size='16sp', background_color=INPUT_BG, foreground_color=TEXT_COLOR, size_hint_y=0.3)
        layout.add_widget(self.note_input)
        save_btn = ModernButton(text='СОХРАНИТЬ', size_hint_y=0.1, font_size='16sp')
        save_btn.bg_color = BTN_PRIMARY
        save_btn.bind(on_press=self.save_note)
        layout.add_widget(save_btn)
        scroll = ScrollView(size_hint_y=0.6)
        self.note_list = BoxLayout(orientation='vertical', size_hint_y=None, spacing=8)
        self.note_list.bind(minimum_height=self.note_list.setter('height'))
        scroll.add_widget(self.note_list)
        layout.add_widget(scroll)
        self.content.add_widget(layout)
        self.refresh_notes()

    def save_note(self, instance):
        if self.note_input.text:
            self.db.add_note(self.note_input.text)
            self.note_input.text = ''
            self.refresh_notes()

    def refresh_notes(self):
        self.note_list.clear_widgets()
        for note in self.db.get_all_notes():
            row = BoxLayout(size_hint_y=None, height=80, spacing=5)
            lbl = Label(text=note[1], font_size='14sp', color=TEXT_COLOR, halign='left', valign='top', size_hint_x=0.85)
            lbl.bind(width=lambda *x: lbl.setter('text_size')(lbl, (lbl.width, None)))
            date_lbl = Label(text=note[2][:10], font_size='10sp', color=(0.5, 0.5, 0.5, 1), size_hint_y=None, height=20)
            text_box = BoxLayout(orientation='vertical')
            text_box.add_widget(lbl)
            text_box.add_widget(date_lbl)
            row.add_widget(text_box)
            del_btn = ModernButton(text='X', size_hint_x=0.15)
            del_btn.bg_color = BTN_DANGER
            del_btn.bind(on_press=lambda x, nid=note[0]: self.delete_note(nid))
            row.add_widget(del_btn)
            self.note_list.add_widget(row)

    def delete_note(self, note_id):
        self.db.delete_note(note_id)
        self.refresh_notes()

    def show_settings(self, instance):
        self.current_tab = 'settings'
        self.clear_content()
        
        # Делаем прокручиваемый список для настроек (чтобы ничего не съезжало)
        scroll = ScrollView()
        layout = BoxLayout(orientation='vertical', spacing=20, padding=[10, 10, 10, 10], size_hint_y=None)
        layout.bind(minimum_height=layout.setter('height'))
        
        # --- Серый экран (Инструкция) ---
        gray_box = BoxLayout(size_hint_y=None, height=60)
        gray_box.add_widget(Label(text='Серый экран (системный)', font_size='18sp', color=TEXT_COLOR))
        info_btn = ModernButton(text='Как включить?', size_hint_x=0.5, font_size='14sp')
        info_btn.bg_color = BTN_SECONDARY
        info_btn.bind(on_press=self.show_gray_info)
        gray_box.add_widget(info_btn)
        layout.add_widget(gray_box)

        # --- Блокировка (Выбор минут) ---
        block_box = BoxLayout(size_hint_y=None, height=60, spacing=10)
        block_box.add_widget(Label(text='Блокировка (мин)', font_size='16sp', color=TEXT_COLOR))
        self.block_spinner = Spinner(text='5', values=['1', '5', '10', '15', '30', '60'], font_size='16sp', background_color=INPUT_BG, color=TEXT_COLOR)
        block_box.add_widget(self.block_spinner)
        layout.add_widget(block_box)

        # --- Кнопка ВКЛ (Блокировка) ---
        block_btn = ModernButton(text='ВКЛЮЧИТЬ БЛОКИРОВКУ', size_hint_y=None, height=60, font_size='16sp')
        block_btn.bg_color = BTN_WARNING
        block_btn.bind(on_press=self.activate_block)
        layout.add_widget(block_btn)

        # --- Кнопка Сброса ---
        reset_btn = ModernButton(text='СБРОСИТЬ ВСЕ ДАННЫЕ', size_hint_y=None, height=60, font_size='16sp')
        reset_btn.bg_color = BTN_DANGER
        reset_btn.bind(on_press=self.reset_data)
        layout.add_widget(reset_btn)

        scroll.add_widget(layout)
        self.content.add_widget(scroll)

    def show_gray_info(self, instance):
        content = BoxLayout(orientation='vertical', padding=15, spacing=10)
        scroll = ScrollView()
        text_layout = BoxLayout(orientation='vertical', size_hint_y=None, spacing=10)
        text_layout.bind(minimum_height=text_layout.setter('height'))
        
        info_text = (
            "[b]Зачем нужен серый экран?[/b]\n"
            "Яркие цвета (красный, синий) вызывают выброс дофамина и заставляют нас листать ленту еще и еще. "
            "Черно-белый режим снижает эту нагрузку, делая телефон скучным, и помогает вернуть фокус на реальную жизнь.\n\n"
            "[b]Как включить на телефоне:[/b]\n"
            "1. Зайдите в Настройки -> Специальные возможности -> Цветовая коррекция (или 'Режим оттенков серого').\n"
            "2. Включите 'Оттенки серого' (Grayscale).\n\n"
            "[b]Или через компьютер (ADB):[/b]\n"
            "1. Подключите телефон к ПК.\n"
            "2. Введите в консоли:\n"
            "adb shell settings put secure accessibility_display_daltonizer_enabled 1\n"
            "adb shell settings put secure accessibility_display_daltonizer 0\n\n"
            "[i]Этот режим невозможно включить в самом приложении из-за политики безопасности Android.[/i]"
        )
        
        lbl = Label(text=info_text, markup=True, font_size='14sp', color=(0,0,0,1), halign='left', valign='top')
        lbl.bind(width=lambda *x: lbl.setter('text_size')(lbl, (lbl.width, None)))
        text_layout.add_widget(lbl)
        scroll.add_widget(text_layout)
        content.add_widget(scroll)
        
        btn = Button(text='Понятно', size_hint_y=0.2, background_color=(0.2,0.6,0.2,1))
        popup = Popup(title='Инструкция: Серый экран', content=content, size_hint=(0.9, 0.8))
        btn.bind(on_press=popup.dismiss)
        content.add_widget(btn)
        popup.open()

    def reset_data(self, instance):
        content = BoxLayout(orientation='vertical', padding=10, spacing=10)
        content.add_widget(Label(text='Вы уверены, что хотите удалить все данные?', color=(0,0,0,1), halign='center'))
        btn_box = BoxLayout(spacing=10, size_hint_y=0.4)
        popup = Popup(title='Подтверждение', content=content, size_hint=(0.9, 0.4))
        yes_btn = Button(text='Да, удалить', background_color=(0.8, 0.2, 0.2, 1))
        no_btn = Button(text='Отмена', background_color=(0.2, 0.2, 0.2, 1))
        def confirm(dt):
            self.db.clear_all_data()
            popup.dismiss()
            self.stats_label.text = 'Сегодня в телефоне: 0 мин'
            self.show_settings(None)
        yes_btn.bind(on_press=confirm)
        no_btn.bind(on_press=popup.dismiss)
        btn_box.add_widget(yes_btn)
        btn_box.add_widget(no_btn)
        content.add_widget(btn_box)
        popup.open()

    def activate_block(self, instance):
        minutes = int(self.block_spinner.text)
        if minutes <= 0: return
        
        if ANDROID:
            try:
                Settings = autoclass('android.provider.Settings')
                # Проверяем разрешение на оверлей
                if not Settings.canDrawOverlays(mActivity):
                    Intent = autoclass('android.content.Intent')
                    Uri = autoclass('android.net.Uri')
                    intent = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + mActivity.getPackageName()))
                    mActivity.startActivity(intent)
                    self.show_popup_notification("Разрешение", "Пожалуйста, разрешите 'Поверх других приложений' и нажмите ВКЛ снова.")
                    return
            except Exception as e:
                print("Permission check error:", e)

        self.db.set_setting('block_time', str(minutes))
        
        # Включаем настоящий оверлей
        if ANDROID:
            show_android_overlay(minutes)
            Clock.schedule_once(lambda dt: hide_android_overlay(), minutes * 60)
        
        # Показываем Kivy-окно (на случай ПК или для красоты)
        content = BoxLayout(orientation='vertical', padding=20, spacing=20)
        content.add_widget(Label(text=f'ТЕЛЕФОН ЗАБЛОКИРОВАН\n\nОсталось: {minutes} мин.', color=(1,1,1,1), font_size='24sp', halign='center', bold=True))
        unlock_btn = ModernButton(text='Экстренная разблокировка', size_hint_y=0.3)
        unlock_btn.bg_color = (0.8, 0.2, 0.2, 1)
        popup = Popup(title='', content=content, size_hint=(1, 1), auto_dismiss=False, background_color=(0.8, 0.1, 0.1, 1))
        
        def manual_unlock(inst):
            popup.dismiss()
            if ANDROID: hide_android_overlay()
            
        unlock_btn.bind(on_press=manual_unlock)
        content.add_widget(unlock_btn)
        popup.open()
        
        Clock.schedule_once(lambda dt: popup.dismiss(), minutes * 60)

    def clear_content(self):
        self.graph = None
        self.content.clear_widgets()

# --- ЗАПУСК ПРИЛОЖЕНИЯ ---
class FocusKeeperApp(App):
    def build(self):
        db_path = os.path.join(self.user_data_dir, 'focus.db')
        return FocusApp(db_path=db_path)

if __name__ == '__main__':
    FocusKeeperApp().run()
