"""One-window desktop interface for the standalone classifier."""

import json
import os
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from time import perf_counter
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    from .classifier import (BASE_MODEL, LABELS, SCORE_FIELDS, SCORE_LABELS, InputError, classify_file,
                             decide, load_predictions, reclassify, save_snapshot, train_from_reviews)
    from .context_ai import AI_VERSION, available, needs_context, review_with_ai
except ImportError:
    from classifier import (BASE_MODEL, LABELS, SCORE_FIELDS, SCORE_LABELS, InputError, classify_file,
                            decide, load_predictions, reclassify, save_snapshot, train_from_reviews)
    from context_ai import AI_VERSION, available, needs_context, review_with_ai

DIRECTORY = Path(__file__).resolve().parent
STATE_NAMES = {'unconfirmed': 'Tự động · chưa xác nhận', 'needs_review': 'Cần xem lại',
               'confirmed': 'Đã xác nhận', 'outside_taxonomy': 'Không thuộc 3 nhóm'}
CHOICES = {'Cần xem lại': '', 'Motivation — Lý do chọn Nhật': 'Motivation',
           'Purpose — Mục tiêu muốn đạt': 'Purpose', 'Preparation — Việc chuẩn bị': 'Preparation',
           'Bỏ dòng (không phù hợp)': 'outside_taxonomy'}
FILTERS = {'Tất cả': None, **{label: ('label', label) for label in LABELS},
           'Cần xem lại': ('review_status', 'needs_review'),
           'Tự động chưa xác nhận': ('review_status', 'unconfirmed'),
           'Đã xác nhận': ('review_status', 'confirmed'),
           'Không thuộc 3 nhóm': ('review_status', 'outside_taxonomy')}


class ClassifierApp:
    def __init__(self, root):
        self.root = root
        self.rows = []
        self.model = BASE_MODEL
        self.source_path = None
        self.source_digest = None
        self.output_path = None
        self.dirty = False
        self.running = False
        self.started_at = None
        self.processing_seconds = None
        self.run_clock = tk.StringVar(value='Thời gian chạy: —')
        self.events = Queue()
        self.progress_events = Queue()
        self.ai_enabled = tk.BooleanVar(value=available())
        self.source = tk.StringVar(value='Chưa mở dữ liệu')
        self.status = tk.StringVar(value='Mở bản nhẹ để phân loại tự động, hoặc thử dữ liệu minh họa.')
        self.counts = tk.StringVar(value='Chưa có dữ liệu')
        self.selection_status = tk.StringVar(value='Đã chọn 0 dòng')
        self.filter = tk.StringVar(value='Tất cả')
        self.choice = tk.StringVar(value=next(iter(CHOICES)))
        root.title('Phân loại văn bản · Du học Nhật Bản')
        root.geometry('1080x760')
        root.minsize(840, 680)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        ttk.Style(root).configure('TButton', padding=(10, 6))
        panel = ttk.Frame(root, padding=16)
        panel.grid(sticky='nsew')
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(5, weight=1)
        panel.rowconfigure(7, weight=1)
        ttk.Label(panel, text='Phân loại Motivation / Purpose / Preparation',
                  font=('Segoe UI', 17, 'bold')).grid(row=0, column=0, sticky='w')
        ai_controls = ttk.Frame(panel)
        ai_controls.grid(row=1, column=0, sticky='ew', pady=(5, 10))
        ai_controls.columnconfigure(2, weight=1)
        self.ai_checkbox = ttk.Checkbutton(ai_controls, text='Dùng AI cục bộ cho câu khó', variable=self.ai_enabled)
        self.ai_checkbox.grid(row=0, column=0, sticky='w', padx=(0, 12))
        self.ai_button = ttk.Button(ai_controls, text='AI đọc lại câu khó', command=self.ai_existing, state='disabled')
        self.ai_button.grid(row=0, column=1, sticky='w', padx=(0, 12))
        ttk.Label(ai_controls, textvariable=self.run_clock).grid(row=0, column=2, sticky='e')
        toolbar = ttk.Frame(panel)
        toolbar.grid(row=2, column=0, sticky='ew')
        self.open_button = ttk.Button(toolbar, text='Mở bản nhẹ & phân loại…', command=self.choose_input)
        self.sample_button = ttk.Button(toolbar, text='Thử dữ liệu minh họa', command=self.use_sample)
        self.resume_button = ttk.Button(toolbar, text='Tiếp tục kết quả…', command=self.resume)
        self.save_button = ttk.Button(toolbar, text='Lưu kết quả…', command=self.save, state='disabled')
        self.learn_button = ttk.Button(toolbar, text='Học từ nhãn đã duyệt', command=self.learn, state='disabled')
        self.buttons = [self.open_button, self.sample_button, self.resume_button, self.save_button, self.learn_button]
        for col, button in enumerate(self.buttons):
            button.grid(row=0, column=col, padx=(0, 8), sticky='w')
        ttk.Entry(panel, textvariable=self.source, state='readonly').grid(row=3, column=0, sticky='ew', pady=8)
        summary = ttk.Frame(panel)
        summary.grid(row=4, column=0, sticky='ew', pady=(0, 8))
        summary.columnconfigure(0, weight=1)
        ttk.Label(summary, textvariable=self.counts, wraplength=480).grid(row=0, column=0, sticky='w')
        self.filter_box = ttk.Combobox(summary, textvariable=self.filter, values=tuple(FILTERS), state='readonly', width=25)
        self.filter_box.grid(row=0, column=1, sticky='e')
        self.filter_box.bind('<<ComboboxSelected>>', lambda event: self.refresh())
        bulk = ttk.Frame(summary)
        bulk.grid(row=1, column=0, columnspan=2, sticky='ew', pady=(5, 0))
        bulk.columnconfigure(2, weight=1)
        self.select_all_button = ttk.Button(bulk, text='Chọn tất cả dòng đang hiện',
                                            command=self.select_visible, state='disabled')
        self.select_all_button.grid(row=0, column=0, padx=(0, 8))
        self.bulk_confirm_button = ttk.Button(bulk, text='Xác nhận nhãn tự động đã chọn',
                                              command=self.confirm_selected, state='disabled')
        self.bulk_confirm_button.grid(row=0, column=1, padx=(0, 8))
        ttk.Label(bulk, textvariable=self.selection_status).grid(row=0, column=2, sticky='w')
        table = ttk.Frame(panel)
        table.grid(row=5, column=0, sticky='nsew')
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, columns=('text', *SCORE_FIELDS, 'label', 'state'),
                                 show='headings', selectmode='extended', height=6)
        columns = [('text', 'Nội dung', 340), *zip(SCORE_FIELDS, SCORE_LABELS, (90, 80, 90, 104)),
                   ('label', 'Nhãn', 148), ('state', 'Trạng thái', 160)]
        for name, title, width in columns:
            self.tree.heading(name, text=title)
            self.tree.column(name, width=width, minwidth=width if name != 'text' else 110,
                             stretch=name == 'text', anchor='center' if name in SCORE_FIELDS else 'w')
        self.tree.grid(row=0, column=0, sticky='nsew')
        scroll = ttk.Scrollbar(table, orient='vertical', command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky='ns')
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind('<<TreeviewSelect>>', lambda event: self.show_selected())
        self.tree.bind('<Control-a>', self.select_visible)
        self.tree.bind('<Button-1>', self.keep_selected_labels)
        self.tree.bind('<Double-Button-1>', self.edit_label_cell)
        self.tree.bind('<F2>', self.edit_selected_label)
        self.label_menu = tk.Menu(self.tree, tearoff=False)
        self.label_menu_value = tk.StringVar(master=self.tree)
        self.label_menu_items = ()
        for name, decision in CHOICES.items():
            self.label_menu.add_radiobutton(
                label=name, value=decision, variable=self.label_menu_value,
                command=lambda value=decision: self.apply_decision(value, items=self.label_menu_items, advance=False),
            )
        ttk.Label(panel, text='Nội dung và căn cứ phân loại · Bấm đúp ô Nhãn để sửa',
                  font=('Segoe UI', 10, 'bold')).grid(row=6, column=0, sticky='w', pady=(10, 4))
        detail = ttk.Frame(panel)
        detail.grid(row=7, column=0, sticky='nsew')
        detail.columnconfigure(0, weight=1)
        detail.rowconfigure(0, weight=1)
        self.detail = tk.Text(detail, wrap='word', height=7, font=('Segoe UI', 11), state='disabled')
        self.detail.grid(row=0, column=0, sticky='nsew')
        detail_scroll = ttk.Scrollbar(detail, orient='vertical', command=self.detail.yview)
        detail_scroll.grid(row=0, column=1, sticky='ns')
        self.detail.configure(yscrollcommand=detail_scroll.set)
        decisions = ttk.Frame(panel)
        decisions.grid(row=8, column=0, sticky='ew', pady=10)
        decisions.columnconfigure(0, weight=1)
        self.choice_box = ttk.Combobox(decisions, textvariable=self.choice, values=tuple(CHOICES), state='disabled', width=38)
        self.choice_box.grid(row=0, column=0, sticky='ew', padx=(0, 8))
        self.confirm_button = ttk.Button(decisions, text='Xác nhận / sửa nhãn', command=self.confirm, state='disabled')
        self.confirm_button.grid(row=0, column=1, padx=(0, 8))
        self.skip_button = ttk.Button(decisions, text='Bỏ dòng', command=lambda: self.apply_decision('outside_taxonomy'), state='disabled')
        self.skip_button.grid(row=0, column=2, padx=(0, 8))
        self.next_button = ttk.Button(decisions, text='Dòng tiếp', command=self.next_row, state='disabled')
        self.next_button.grid(row=0, column=3)
        footer = ttk.Frame(panel)
        footer.grid(row=9, column=0, sticky='ew')
        footer.columnconfigure(0, weight=1)
        ttk.Label(footer, textvariable=self.status, wraplength=620).grid(row=0, column=0, sticky='w')
        self.folder_button = ttk.Button(footer, text='Mở nơi lưu', command=self.open_output, state='disabled')
        self.folder_button.grid(row=0, column=1, sticky='e')

    def allow_replace(self):
        return not self.dirty or messagebox.askyesno('Kết quả chưa lưu', 'Bỏ thay đổi chưa lưu để mở dữ liệu khác?', parent=self.root)

    def set_busy(self, busy):
        self.running = busy
        if busy:
            self.started_at = perf_counter()
            self.run_clock.set('Thời gian chạy: 0.0 giây')
        elif self.started_at is not None:
            self.run_clock.set(f'Thời gian chạy: {perf_counter() - self.started_at:.1f} giây')
            self.started_at = None
        for button in self.buttons:
            button.configure(state='disabled' if busy else 'normal')
        if not self.rows:
            self.save_button.configure(state='disabled')
        self.confirm_button.configure(state='disabled')
        self.choice_box.configure(state='disabled')
        self.next_button.configure(state='disabled' if busy or not self.rows else 'normal')
        self.ai_checkbox.configure(state='disabled' if busy else 'normal')
        self.update_ai_button()
        if not busy:
            self.update_learn_button()
        self.show_selected()

    def choose_input(self):
        if not self.allow_replace():
            return
        path = filedialog.askopenfilename(title='Chọn clean_light.csv (bản nhẹ)', filetypes=[('CSV UTF-8', '*.csv')], parent=self.root)
        if path:
            self.start(Path(path))

    def use_sample(self):
        if self.allow_replace():
            self.start(DIRECTORY / 'sample_input.csv')

    def start(self, path):
        if self.running:
            return
        self.set_busy(True)
        self.status.set('Đang đọc và phân loại…')
        Thread(target=self.process, args=(path, self.ai_enabled.get()), daemon=True).start()
        self.root.after(60, self.check_result)

    def process(self, path, use_ai=False):
        try:
            model = BASE_MODEL if path == DIRECTORY / 'sample_input.csv' else self.model
            rows, digest = classify_file(path, model)
            if use_ai:
                self.process_ai(path, rows, digest)
            else:
                self.events.put((path, rows, digest, '', False))
        except Exception as exc:
            self.events.put((path, None, None, str(exc), False))

    def process_ai(self, path, rows, digest, existing=False):
        def progress(done, total):
            self.progress_events.put((done, total))

        try:
            updated, count, warning = review_with_ai(rows, progress)
            assigned = sum(before['rule_version'] != AI_VERSION and after['rule_version'] == AI_VERSION
                           and after['review_status'] == 'unconfirmed' for before, after in zip(rows, updated))
            result = f'AI đã đọc {count} dòng và đề xuất nhãn cho {assigned} dòng.'
            if warning:
                result += f' {warning} Kết quả hiện có vẫn dùng được.'
            elif not count:
                result = 'Không có câu mới trong danh sách chờ AI.'
            self.events.put((path, updated, digest, result, existing))
        except Exception as exc:
            self.events.put((path, rows, digest, f'AI gặp lỗi. Đã giữ kết quả hiện có. {exc}', existing))

    def ai_existing(self):
        if self.running or not self.rows:
            return
        self.set_busy(True)
        self.status.set('Đang mở mô hình AI cục bộ…')
        Thread(target=self.process_ai, args=(self.source_path, self.rows, self.source_digest, True), daemon=True).start()
        self.root.after(60, self.check_result)

    def check_result(self):
        if self.started_at is not None:
            self.run_clock.set(f'Thời gian chạy: {perf_counter() - self.started_at:.1f} giây')
        while not self.progress_events.empty():
            done, total = self.progress_events.get_nowait()
            self.status.set(f'AI cục bộ đang đọc câu khó · {done}/{total}')
        try:
            path, rows, digest, notice, existing = self.events.get_nowait()
        except Empty:
            self.root.after(60, self.check_result)
            return
        if rows is None:
            self.status.set(notice)
            self.set_busy(False)
            return
        if existing:
            selected = self.tree.selection()
            self.dirty = self.dirty or self.rows != rows
            self.rows = rows
            self.refresh(selected[0] if selected else None)
        else:
            self.adopt(path, rows, digest, True)
        if self.started_at is not None:
            self.processing_seconds = perf_counter() - self.started_at
        self.status.set(notice or 'Đã phân loại. Chọn từng dòng để kiểm tra hoặc sửa nhãn tự động.')
        self.set_busy(False)

    def adopt(self, path, rows, digest=None, dirty=False):
        self.source_path, self.rows, self.source_digest = path, rows, digest
        self.source.set(str(path))
        self.output_path = None
        self.processing_seconds = None
        if not self.running:
            self.run_clock.set('Thời gian chạy: —')
        self.folder_button.configure(state='disabled')
        self.dirty = dirty
        self.filter.set('Tất cả')
        self.refresh()
        self.save_button.configure(state='normal')

    def resume(self):
        if not self.allow_replace():
            return
        path = filedialog.askopenfilename(title='Chọn predictions.csv đã lưu', filetypes=[('CSV UTF-8', '*.csv')], parent=self.root)
        if not path:
            return
        try:
            rows = load_predictions(path)
        except (InputError, OSError) as exc:
            self.status.set(str(exc))
            return
        snapshot_path = Path(path)
        self.adopt(snapshot_path, rows)
        if snapshot_path.name == 'predictions.csv':
            try:
                summary = json.loads(snapshot_path.with_name('summary.json').read_text(encoding='utf-8'))
            except (OSError, ValueError):
                summary = None
            if isinstance(summary, dict) and summary.get('total_rows') == len(rows):
                source, digest = summary.get('source_path'), summary.get('source_sha256')
                if (isinstance(source, str) and Path(source).is_absolute()
                        and isinstance(digest, str) and len(digest) == 64
                        and all(ch in '0123456789abcdef' for ch in digest)):
                    self.source_path, self.source_digest = Path(source), digest
        self.status.set('Đã mở kết quả cũ và giữ nguyên các nhãn đã xác nhận.')

    def update_learn_button(self):
        has_reviews = any(row['review_status'] in ('confirmed', 'outside_taxonomy') for row in self.rows)
        self.learn_button.configure(state='normal' if has_reviews and not self.running else 'disabled')

    def update_ai_button(self):
        pending = any(needs_context(row) for row in self.rows)
        self.ai_button.configure(state='normal' if pending and not self.running else 'disabled')

    def learn(self):
        model = train_from_reviews(self.rows)
        count = model.reviewed_text_count
        if not count:
            self.status.set('Chưa có quyết định duyệt nhất quán để học.')
            return
        selected = self.tree.selection()
        self.model = model
        self.rows = [old if old['rule_version'].startswith('ai-') else new
                     for old, new in zip(self.rows, reclassify(self.rows, model))]
        self.dirty = True
        self.refresh(selected[0] if selected else None)
        self.status.set(f'Đã học từ {count} dòng đã duyệt và cập nhật điểm. Bấm Lưu kết quả để giữ thay đổi.')

    def matches_filter(self, row):
        criterion = FILTERS[self.filter.get()]
        return criterion is None or row[criterion[0]] == criterion[1]

    def refresh(self, preferred=None, *, selected_items=()):
        self.tree.delete(*self.tree.get_children())
        for i, row in enumerate(self.rows):
            if self.matches_filter(row):
                scores = [f'{row[field]}%' for field in SCORE_FIELDS]
                self.tree.insert('', 'end', iid=str(i), values=(
                    row['cleaned_text'][:160], *scores, row['label'] or '—', STATE_NAMES[row['review_status']]))
        counts = {state: sum(r['review_status'] == state for r in self.rows) for state in STATE_NAMES}
        self.counts.set(f"{len(self.rows)} dòng · {counts['needs_review']} cần xem lại · {counts['unconfirmed']} tự động · {counts['confirmed']} đã xác nhận · {counts['outside_taxonomy']} ngoài nhóm")
        groups = [f"{name} {sum(r['label'] == name for r in self.rows)}" for name in LABELS]
        self.counts.set(self.counts.get() + '\n' + ' · '.join(groups))
        children = self.tree.get_children()
        if children:
            visible = set(children)
            kept = tuple(item for item in selected_items if item in visible)
            focus = preferred if preferred in (kept or visible) else (kept or children)[0]
            self.tree.selection_set(kept or (focus,))
            self.tree.focus(focus)
            self.tree.see(focus)
        self.show_selected()
        self.update_learn_button()
        self.update_ai_button()

    def show_selected(self):
        selection = self.tree.selection()
        confirmable = sum(self.rows[int(item)]['review_status'] == 'unconfirmed' for item in selection)
        self.selection_status.set(f'Đã chọn {len(selection)} dòng · {confirmable} chờ xác nhận')
        has_visible = bool(self.tree.get_children())
        self.select_all_button.configure(state='normal' if has_visible and not self.running else 'disabled')
        self.bulk_confirm_button.configure(state='normal' if confirmable and not self.running else 'disabled')
        self.detail.configure(state='normal')
        self.detail.delete('1.0', 'end')
        enabled = bool(selection) and not self.running
        multiple = len(selection) > 1
        self.choice_box.configure(state='readonly' if enabled else 'disabled')
        self.confirm_button.configure(state='normal' if enabled else 'disabled',
                                      text=f'Áp dụng cho {len(selection)} dòng' if multiple else 'Xác nhận / sửa nhãn')
        self.skip_button.configure(state='normal' if enabled and not multiple else 'disabled')
        self.next_button.configure(state='normal' if enabled and not multiple else 'disabled')
        if selection:
            focused = self.tree.focus()
            row = self.rows[int(focused if focused in selection else selection[0])]
            scores = '    ·    '.join(f'{label} {row[field]}%' for label, field in zip(SCORE_LABELS, SCORE_FIELDS))
            if row['review_status'] == 'needs_review':
                decision = 'Cần xem lại · Chưa gán nhãn'
            else:
                decision = STATE_NAMES[row['review_status']]
                if row['label']:
                    decision += f" · {row['label']}"
            detail = f"{scores}\n{decision}\n\nLý do\n{row['reason']}"
            if row['evidence']:
                detail += f"\nCăn cứ: {row['evidence']}"
            detail += f"\n\n{row['cleaned_text']}\n\nMã dòng: {row['record_id']}"
            self.detail.insert('1.0', detail)
            selected = 'outside_taxonomy' if row['review_status'] == 'outside_taxonomy' else row['label']
            if multiple:
                self.choice.set('Chọn nhãn cho các dòng đã chọn…')
            else:
                self.choice.set(next(name for name, value in CHOICES.items() if value == selected))
        self.detail.configure(state='disabled')

    def select_visible(self, _event=None):
        items = self.tree.get_children()
        if self.running or not items:
            return 'break'
        self.tree.selection_set(items)
        if self.tree.focus() not in items:
            self.tree.focus(items[0])
        self.tree.focus_set()
        self.show_selected()
        return 'break'

    def confirm_selected(self):
        if self.running:
            return
        items = self.tree.selection()
        rows = [self.rows[int(item)] for item in items]
        pending = [row for row in rows if row['review_status'] == 'unconfirmed']
        if not pending:
            return
        for row in pending:
            decide(row, row['label'])
        self.dirty = True
        self.refresh(self.tree.focus(), selected_items=items)
        message = f'Đã xác nhận nhãn của {len(pending)} dòng.'
        if len(pending) != len(rows):
            message += f' {len(rows) - len(pending)} dòng đã chọn không cần hoặc chưa thể xác nhận.'
        self.status.set(message + ' Bấm Lưu kết quả để giữ thay đổi.')

    def confirm(self):
        if self.choice.get() not in CHOICES:
            self.status.set('Chọn một nhãn trong danh sách rồi bấm Áp dụng.')
            return
        self.apply_decision(CHOICES[self.choice.get()])

    def edit_label_cell(self, event):
        if self.tree.identify_region(event.x, event.y) != 'cell':
            return
        column = self.tree.identify_column(event.x)
        if self.tree.column(column, 'id') != 'label':
            return
        return self.post_label_menu(self.tree.identify_row(event.y))

    def keep_selected_labels(self, event):
        # Preserve a group through the first click of a double-click on its label.
        selection = self.tree.selection()
        if len(selection) > 1 and not event.state & 0x0005 and self.tree.identify_region(event.x, event.y) == 'cell':
            column = self.tree.identify_column(event.x)
            if self.tree.column(column, 'id') == 'label' and self.tree.identify_row(event.y) in selection:
                self.tree.focus_set()
                return 'break'

    def edit_selected_label(self, _event):
        selection = self.tree.selection()
        if selection:
            focused = self.tree.focus()
            return self.post_label_menu(focused if focused in selection else selection[0])

    def post_label_menu(self, item):
        if self.running or not item or not self.tree.exists(item):
            return
        self.tree.see(item)
        box = self.tree.bbox(item, 'label')
        if not box:
            return
        x, y, _, height = box
        if item not in self.tree.selection():
            self.tree.selection_set(item)
        self.tree.focus(item)
        self.label_menu_items = self.tree.selection()
        row = self.rows[int(item)]
        value = 'outside_taxonomy' if row['review_status'] == 'outside_taxonomy' else row['label']
        self.label_menu_value.set(value if len(self.label_menu_items) == 1 else 'mixed')
        try:
            self.label_menu.tk_popup(self.tree.winfo_rootx() + x, self.tree.winfo_rooty() + y + height)
        finally:
            self.label_menu.grab_release()
        return 'break'

    def apply_decision(self, decision, *, items=None, advance=True):
        selection = self.tree.selection() if items is None else items
        if self.running or not selection or not all(self.tree.exists(item) for item in selection):
            return
        if len(selection) > 1:
            for item in selection:
                decide(self.rows[int(item)], decision)
            self.dirty = True
            self.refresh(self.tree.focus(), selected_items=selection)
            self.status.set(f'Đã cập nhật {len(selection)} dòng. Bấm Lưu kết quả để giữ thay đổi.')
            return
        item = selection[0]
        row = self.rows[int(item)]
        if not decision and row['review_status'] == 'needs_review':
            self.status.set('Chọn một nhãn chính hoặc bấm Bỏ dòng nếu nội dung không phù hợp.')
            return
        children = self.tree.get_children()
        index = children.index(item)
        decide(row, decision)
        still_visible = self.matches_filter(row)
        preferred = item
        if advance or not still_visible:
            if index + 1 < len(children):
                preferred = children[index + 1]
            elif not still_visible and index > 0:
                preferred = children[index - 1]
        self.dirty = True
        self.refresh(preferred)
        self.status.set('Đã ghi quyết định. Bấm Lưu kết quả để giữ thay đổi.')

    def next_row(self):
        children = self.tree.get_children()
        selected = self.tree.selection()
        if not children:
            return
        index = children.index(selected[0]) if selected else -1
        item = children[min(index + 1, len(children) - 1)]
        self.tree.selection_set(item)
        self.tree.focus(item)
        self.tree.see(item)
        self.show_selected()

    def save(self):
        if not self.rows or self.running:
            return
        parent = filedialog.askdirectory(title='Chọn nơi lưu (sẽ tạo thư mục kết quả mới)', initialdir=str(DIRECTORY), parent=self.root)
        if not parent:
            return
        try:
            output = save_snapshot(self.rows, parent, self.source_path, self.source_digest,
                                   processing_seconds=self.processing_seconds)
        except (InputError, OSError) as exc:
            self.status.set('Chưa lưu được: ' + str(exc))
            return
        self.output_path = output
        self.folder_button.configure(state='normal')
        self.dirty = False
        self.status.set('Đã lưu vào ' + str(output) + '. Nhãn tự động vẫn là nhãn chưa xác minh.')

    def open_output(self):
        if self.output_path:
            os.startfile(self.output_path)

    def close(self):
        if self.running:
            self.status.set('Đang phân loại, hãy chờ xử lý xong trước khi đóng.')
            return
        if self.dirty and not messagebox.askyesno('Kết quả chưa lưu', 'Đóng và bỏ các thay đổi chưa lưu?', parent=self.root):
            return
        self.root.destroy()


def main():
    root = tk.Tk()
    ClassifierApp(root)
    root.mainloop()


if __name__ == '__main__':
    main()
