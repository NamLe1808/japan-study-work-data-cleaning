"""Windows interface for the existing CSV cleaning pipeline."""

import csv
import json
from datetime import datetime
import os
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Thread
from time import monotonic
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.font import nametofont
from uuid import uuid4

from clean import FIELDS, InputError, load_config, run, apply_batch_review, read_review_rows, describe_reasons


DIRECTORY = Path(__file__).resolve().parent
SESSION_PATH = DIRECTORY / 'ket_qua' / 'NOI_BO' / 'gui_session.json'
TITLE = 'Làm sạch dữ liệu CSV'
ERROR_MESSAGES = {
    'REVIEW_DETAILS_MISSING': 'Hãy để phiếu duyệt cùng thư mục chi_tiet của lượt chạy đó.',
    'CSV_HEADER_INVALID': 'Tiêu đề CSV sai. Hãy kiểm tra tên và thứ tự 13 cột đầu.',
    'CSV_PARSE_OR_ENCODING_ERROR': 'CSV có lỗi định dạng hoặc mã hóa. Hãy kiểm tra dấu ngoặc kép và lưu lại bằng UTF-8.',
    'CSV_READ_FAILED': 'Không đọc được tệp CSV. Hãy kiểm tra tệp còn ở vị trí đã chọn.',
    'CONFIG_INVALID': 'Cấu hình pipeline có lỗi. Hãy kiểm tra tệp config.json.',
    'CONFIG_STOPWORDS_INVALID': 'Danh sách từ dừng có lỗi. Hãy kiểm tra stopwords trong config.json.',
    'CONFIG_TEENCODE_INVALID': 'Cấu hình teencode có lỗi. Hãy kiểm tra teencode_policy.json và replacements.json.',
    'UNDERTHESEA_LOAD_FAILED': 'Không tải được Underthesea. Xem bước cài thư viện trong README.md.',
    'OUTPUT_ALREADY_EXISTS': 'Thư mục kết quả đã tồn tại. Hãy chạy lại để tạo thư mục mới.',
    'REVIEW_HEADER_INVALID': 'Hãy chọn can_duyet.csv có đủ các cột quyết định duyệt.',
    'REVIEW_SOURCE_MISMATCH_OR_DUPLICATE': 'Phiếu duyệt không khớp CSV/cấu hình hiện tại hoặc có dòng lặp. Hãy dùng phiếu của lượt chạy mới nhất với đúng CSV đầu vào.',
    'REVIEW_DECISION_OR_REVIEWER_INVALID': 'Điền mã người duyệt và KEEP, DROP hoặc ESCALATE; để trống quyết định nếu chưa duyệt.',
    'REVIEW_KEEP_REQUIRES_VALID_NONDROP_ROW': 'Không thể KEEP dòng đã bị loại hoặc lỗi dữ liệu. Hãy sửa CSV đầu vào và chạy lại.',
}


def explain_reasons(value):
    return describe_reasons(value)


def input_problem(path):
    if path is None:
        return 'Hãy chọn CSV dữ liệu cào gốc trước khi mở hoặc áp dụng kết quả duyệt.'
    if not path.is_file() or path.suffix.lower() != '.csv':
        return 'Không đọc được CSV đầu vào. Hãy chọn lại tệp dữ liệu cào gốc.'
    try:
        with path.open(encoding='utf-8-sig', newline='') as stream:
            header = next(csv.reader(stream, strict=True), [])
    except (OSError, UnicodeError, csv.Error):
        return 'Không đọc được tiêu đề CSV. Hãy kiểm tra tệp dữ liệu cào gốc và lưu bằng UTF-8.'
    columns = set(header)
    if ({'row_ref', 'run_id'} <= columns or
            ('status' in columns and columns & {'cleaned_text', 'analysis_text'}) or
            {'review_reason', 'decision'} <= columns):
        return ('Bạn đang chọn tệp kết quả/phiếu duyệt làm đầu vào. '
                'Để duyệt, bấm “Mở file cần duyệt…” và chọn can_duyet.csv. '
                'Để chạy làm sạch, hãy chọn CSV dữ liệu cào gốc.')
    if tuple(header[:len(FIELDS)]) != FIELDS:
        return 'CSV đầu vào phải là dữ liệu cào gốc có đúng tên và thứ tự 13 cột. Không dùng tệp kết quả lọc.'
    return ''


class CleanerApp:
    def __init__(self, root):
        self.root = root
        self.input_path = None
        self.output_parent = DIRECTORY / 'ket_qua'
        self.output_path = None
        self.running = False
        self.review_window = None
        self.review_rows = {}
        self.previous_output = None
        self.events = SimpleQueue()
        self.progress_events = SimpleQueue()
        self.progress_started = monotonic()
        self.latest_progress = ('Đang chuẩn bị', 0, 0)
        self.last_session = self.read_session()
        ttk.Style(root).configure('TButton', font=('Segoe UI', 10), padding=(12, 7), width=0)

        root.title(TITLE)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.columnconfigure(0, weight=1)

        panel = ttk.Frame(root, padding=(24, 20))
        panel.grid(sticky='ew')
        panel.columnconfigure(0, weight=1)
        ttk.Label(panel, text=TITLE, font=('Segoe UI', 19, 'bold')).grid(sticky='w')

        ttk.Label(panel, text='Tệp CSV đầu vào').grid(sticky='w', pady=(20, 5))
        self.input_text = tk.StringVar(value='Chưa chọn tệp')
        self.path_field(panel, self.input_text)

        input_actions = ttk.Frame(panel)
        input_actions.grid(sticky='w', pady=(8, 0))
        self.choose_input_button = ttk.Button(input_actions, text='Chọn tệp CSV', command=self.choose_input)
        self.choose_input_button.grid(row=0, column=0)
        self.sample_button = ttk.Button(input_actions, text='Dùng CSV mẫu', command=self.use_sample)
        self.sample_button.grid(row=0, column=1, padx=(8, 0))

        ttk.Label(panel, text='Nơi lưu kết quả').grid(sticky='w', pady=(16, 5))
        self.output_text = tk.StringVar(value=str(self.output_parent))
        self.path_field(panel, self.output_text)
        self.choose_output_button = ttk.Button(panel, text='Đổi thư mục', command=self.choose_output)
        self.choose_output_button.grid(sticky='w', pady=(8, 0))

        ttk.Separator(panel).grid(sticky='ew', pady=16)
        actions = ttk.Frame(panel)
        actions.grid(sticky='ew')
        actions.columnconfigure((0, 1), weight=1, uniform='actions')
        self.run_button = ttk.Button(actions, text='Chạy làm sạch', command=self.start, state='disabled')
        self.run_button.grid(row=0, column=0, sticky='ew')
        self.open_button = ttk.Button(actions, text='Mở thư mục kết quả', command=self.open_output,
                                      state='disabled')
        self.open_button.grid(row=0, column=1, padx=(8, 0), sticky='ew')

        review_actions = ttk.LabelFrame(panel, text='Duyệt kết quả đã có', padding=12)
        review_actions.grid(sticky='ew', pady=(16, 0))
        review_actions.columnconfigure((0, 1), weight=1, uniform='review')
        self.batch_button = ttk.Button(review_actions, text='Duyệt nhiều dòng', command=self.open_review, state='disabled')
        self.batch_button.grid(row=1, column=0, sticky='ew', pady=(8, 0))
        self.load_result_button = ttk.Button(review_actions, text='Mở thư mục kết quả cũ', command=self.load_result)
        self.load_result_button.grid(row=1, column=1, padx=(8, 0), pady=(8, 0), sticky='ew')
        self.open_review_file_button = ttk.Button(review_actions, text='Mở file cần duyệt', command=self.choose_review_file)
        self.open_review_file_button.grid(row=0, column=0, sticky='ew')
        self.resume_button = ttk.Button(review_actions, text='Tiếp tục phiên trước', command=self.resume_review)
        self.resume_button.grid(row=0, column=1, padx=(8, 0), sticky='ew')
        self.resume_button.state(['!disabled'] if self.last_session else ['disabled'])
        self.review_button = ttk.Button(panel, text='Áp dụng phiếu đã điền trong Excel', command=self.choose_reviews,
                                       state='disabled')
        self.review_button.grid(sticky='w', pady=(10, 0))
        self.result_text = tk.StringVar(value='Phiên trước: ' + self.last_session.get('output', '') if self.last_session else 'Chưa mở kết quả. Có thể chọn file cần duyệt ngay.')
        result_label = ttk.Label(panel, textvariable=self.result_text, justify='left')
        result_label.grid(sticky='ew', pady=(10, 0))

        self.status = tk.StringVar(value='Chọn CSV của bạn hoặc dùng tệp mẫu để thử.')
        status_label = ttk.Label(panel, textvariable=self.status, justify='left')
        status_label.grid(sticky='ew', pady=(12, 0))
        panel.rowconfigure(status_label.grid_info()['row'], minsize=3 * nametofont('TkDefaultFont').metrics('linespace') + 12)
        def wrap_labels(event):
            for label in (status_label, result_label):
                label.configure(wraplength=max(1, event.width - 48))
        panel.bind('<Configure>', wrap_labels)
        result_label.configure(wraplength=560)

        root.update_idletasks()
        root.minsize(max(root.winfo_reqwidth(), 440), root.winfo_reqheight())
        root.geometry(f'{max(root.winfo_reqwidth(), 660)}x{root.winfo_reqheight()}')
        self.choose_input_button.focus_set()

    @staticmethod
    def read_session():
        try:
            saved = json.loads(SESSION_PATH.read_text(encoding='utf-8'))
            if isinstance(saved, dict) and isinstance(saved.get('output'), str):
                return saved
        except (OSError, ValueError):
            pass
        return {}

    def save_session(self):
        saved = {'output': str(self.output_path.resolve()),
                 'input': str(self.input_path.resolve()) if self.input_path else None,
                 'output_parent': str(self.output_parent.resolve())}
        try:
            SESSION_PATH.parent.mkdir(parents=True, exist_ok=True)
            temp = SESSION_PATH.with_name('gui_session.' + uuid4().hex + '.tmp')
            temp.write_text(json.dumps(saved, ensure_ascii=False), encoding='utf-8')
            temp.replace(SESSION_PATH)
        except OSError:
            self.status.set(self.status.get() + '\nKhông lưu được phiên. Lần sau hãy mở file cần duyệt trong thư mục kết quả mới nhất.')
            return
        self.last_session = saved
        self.resume_button.state(['!disabled'])

    def resume_review(self):
        if not self.running and self.last_session:
            self.open_review_file(Path(self.last_session['output']) / 'can_duyet.csv')

    @staticmethod
    def path_field(panel, variable):
        entry = ttk.Entry(panel, textvariable=variable, state='readonly', width=44)
        entry.grid(sticky='ew', ipady=3)

    def choose_input(self):
        selected = filedialog.askopenfilename(parent=self.root, title='Chọn tệp CSV đầu vào',
                                              filetypes=[('Tệp CSV', '*.csv')])
        if selected:
            path = Path(selected)
            if path.name.lower() == 'can_duyet.csv':
                self.open_review_file(path)
            else:
                self.set_input(path)

    def choose_review_file(self):
        if self.running:
            return
        selected = filedialog.askopenfilename(parent=self.root, title='Chọn can_duyet.csv để duyệt trong giao diện',
                                              filetypes=[('Tệp cần duyệt', 'can_duyet.csv'), ('Tệp CSV', '*.csv')])
        if selected:
            self.open_review_file(Path(selected))

    def open_review_file(self, path):
        if self.running:
            return
        folder = path.parent
        try:
            if path.name.lower() != 'can_duyet.csv':
                raise ValueError('wrong file')
            report = json.loads((folder / 'chi_tiet' / 'summary.json').read_text(encoding='utf-8'))
            if not {'PASS', 'REVIEW', 'DROP'} <= report['status_counts'].keys():
                raise ValueError('old schema')
            read_review_rows(path)
        except (OSError, ValueError, KeyError, TypeError, csv.Error, InputError):
            self.status.set('Không mở được phiếu duyệt. Chọn can_duyet.csv trong thư mục kết quả còn đầy đủ thư mục chi_tiet.')
            return
        if report.get('inputs', 1) != 1:
            self.status.set('Kết quả này ghép nhiều CSV gốc. Hãy áp dụng phiếu bằng dòng lệnh với đầy đủ các CSV gốc theo đúng thứ tự.')
            return
        source = None
        try:
            saved = json.loads((folder / 'NOI_BO' / 'input_sources.json').read_text(encoding='utf-8'))
            if isinstance(saved, list) and len(saved) == 1 and isinstance(saved[0], str):
                candidate = Path(saved[0])
                if not input_problem(candidate):
                    source = candidate
        except (OSError, ValueError, TypeError):
            pass
        # A source selected for a different dataset must never be reused silently.
        if source is None and self.last_session.get('output') == str(folder.resolve()):
            saved_input = self.last_session.get('input')
            if isinstance(saved_input, str) and not input_problem(Path(saved_input)):
                source = Path(saved_input)
        self.reset_result()
        self.input_path = source
        self.input_text.set(str(source) if source else 'Chưa liên kết CSV gốc; vẫn có thể đọc danh sách cần duyệt')
        self.output_parent = folder.parent
        self.output_text.set(str(self.output_parent))
        self.events.put((folder, report))
        self.check_result()
        self.open_review()

    def use_sample(self):
        self.set_input(DIRECTORY / 'sample_input.csv')

    def set_input(self, path):
        problem = input_problem(path)
        if problem:
            self.input_path = None
            self.input_text.set('Chưa chọn đúng CSV dữ liệu cào gốc')
            self.reset_result()
            for button in (self.run_button, self.review_button):
                button.state(['disabled'])
            self.status.set(problem)
            return
        self.input_path = path
        self.input_text.set(str(path))
        self.run_button.state(['!disabled'])
        self.review_button.state(['!disabled'])
        self.load_result_button.state(['!disabled'])
        self.reset_result()

    def choose_output(self):
        selected = filedialog.askdirectory(parent=self.root, title='Chọn nơi lưu kết quả',
                                           initialdir=self.output_parent if self.output_parent.is_dir() else DIRECTORY)
        if selected:
            self.output_parent = Path(selected)
            self.output_text.set(selected)
            self.reset_result()

    def reset_result(self):
        self.output_path = None
        self.batch_button.state(['disabled'])
        if self.review_window is not None and self.review_window.winfo_exists():
            self.review_window.destroy()
        self.review_window = None
        self.open_button.state(['disabled'])
        self.status.set('Sẵn sàng. Mỗi lần chạy tạo một thư mục mới.' if self.input_path
                        else 'Chọn CSV của bạn hoặc dùng tệp mẫu để thử.')

    def choose_reviews(self):
        selected = filedialog.askopenfilename(parent=self.root, title='Chọn can_duyet.csv đã điền quyết định cho CSV đầu vào hiện tại',
                                              filetypes=[('Tệp CSV', '*.csv')])
        if selected:
            self.start(Path(selected))

    def start(self, decisions=None, batch=None):
        if self.running or not self.ensure_input_ready():
            return
        self.previous_output = self.output_path
        self.running = True
        self.progress_started = monotonic()
        self.latest_progress = ('Đang chuẩn bị', 0, 0)
        for button in (self.choose_input_button, self.sample_button, self.choose_output_button, self.run_button, self.review_button, self.batch_button, self.load_result_button, self.open_button, self.open_review_file_button, self.resume_button):
            button.state(['disabled'])
        self.status.set('Đang làm sạch CSV…')
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        destination = self.output_parent / f'ket_qua_{stamp}_{uuid4().hex[:8]}'
        if self.review_window is not None and self.review_window.winfo_exists():
            for button in self.decision_buttons:
                button.state(['disabled'])
            self.review_status.set('Đang áp dụng quyết định và cập nhật các tệp…')
        Thread(target=self.process, args=(self.input_path, destination, decisions, batch)).start()
        self.root.after(75, self.check_result)

    def process(self, input_path, destination, decisions=None, batch=None):
        problem = input_problem(input_path)
        if problem:
            self.events.put((None, problem))
            return
        try:
            config = load_config(DIRECTORY / 'config.json')
        except (KeyError, TypeError, ValueError, OSError):
            self.events.put((None, ERROR_MESSAGES['CONFIG_INVALID']))
            return
        try:
            if batch is not None:
                previous, choices, reviewer = batch
                report = apply_batch_review([input_path], config, previous, destination, choices, reviewer,
                                            progress=self.report_progress)
            else:
                report = run([input_path], config, destination, local_review=True, decisions=decisions,
                             progress=self.report_progress)
        except InputError as error:
            code = str(error).split('. ', 1)[0].split()[-1]
            self.events.put((None, ERROR_MESSAGES.get(code, 'Không thể đọc hoặc xử lý tệp CSV.')))
        except OSError:
            self.events.put((None, 'Không ghi được kết quả. Hãy chọn thư mục khác có quyền ghi.'))
        except Exception:
            self.events.put((None, 'Xử lý thất bại. Hãy thử CSV mẫu để kiểm tra cài đặt.'))
        else:
            # Private convenience metadata; never changes cleaning rules or run IDs.
            try:
                private = destination / 'NOI_BO'
                private.mkdir(exist_ok=True)
                (private / 'input_sources.json').write_text(
                    json.dumps([str(input_path.resolve())], ensure_ascii=False), encoding='utf-8')
            except OSError:
                pass  # The completed result remains usable with manual source selection.
            self.events.put((destination, report))

    def report_progress(self, stage, done, total):
        self.progress_events.put((stage, done, total))

    def check_result(self):
        while not self.progress_events.empty():
            self.latest_progress = self.progress_events.get_nowait()
        try:
            destination, result = self.events.get_nowait()
        except Empty:
            stage, done, total = self.latest_progress
            elapsed = int(monotonic() - self.progress_started)
            detail = f' — {done}/{total} dòng' if total else ''
            message = f'{stage}{detail}\nĐã chạy {elapsed // 60} phút {elapsed % 60:02d} giây.'
            self.status.set(message)
            if self.review_window is not None and self.review_window.winfo_exists():
                self.review_status.set(message)
            self.root.after(75, self.check_result)
            return
        self.running = False
        for button in (self.choose_input_button, self.sample_button, self.choose_output_button, self.run_button, self.review_button, self.batch_button, self.load_result_button, self.open_button, self.open_review_file_button, self.resume_button):
            button.state(['!disabled'])
        for button in (self.run_button, self.review_button):
            button.state(['disabled'] if input_problem(self.input_path) else ['!disabled'])
        self.resume_button.state(['!disabled'] if self.last_session else ['disabled'])
        if destination is None:
            self.status.set(result)
            if self.output_path is None:
                self.batch_button.state(['disabled'])
                self.open_button.state(['disabled'])
            if self.review_window is not None and self.review_window.winfo_exists():
                self.review_status.set(result)
                for button in self.decision_buttons:
                    button.state(['!disabled'])
            return
        self.output_path = destination
        self.open_button.state(['!disabled'])
        counts = result['status_counts']
        target = result['target_entries']
        target_status = f'Đã đủ {target} dòng đạt.' if result['meets_target'] else result['warning']
        self.status.set(f"Đã xuất kết quả cho {result['rows']} dòng.\n"
                        f"{counts['PASS']} đạt · {counts['REVIEW']} cần duyệt · {counts['DROP']} bị loại\n"
                        f'{target_status}')
        self.result_text.set('Kết quả đang mở: ' + str(destination))
        self.save_session()
        self.batch_button.state(['!disabled'])
        if self.review_window is not None and self.review_window.winfo_exists():
            self.refresh_review()

    def ensure_input_ready(self):
        problem = input_problem(self.input_path)
        if not problem:
            return True
        self.status.set(problem)
        if self.review_window is not None and self.review_window.winfo_exists():
            self.review_status.set(problem)
        return False

    def load_result(self):
        if self.running:
            return
        selected = filedialog.askdirectory(parent=self.root, title='Chọn thư mục có can_duyet.csv')
        if selected:
            self.open_review_file(Path(selected) / 'can_duyet.csv')

    def link_review_source(self):
        if not input_problem(self.input_path):
            return True
        parent = self.review_window or self.root
        messagebox.showinfo(TITLE, 'Để lưu quyết định và cập nhật các bản sạch, hãy chọn CSV cào gốc của bộ kết quả đang mở. Không cần chạy lọc trước.', parent=parent)
        selected = filedialog.askopenfilename(parent=parent, title='Chọn CSV cào gốc của bộ kết quả đang duyệt',
                                              filetypes=[('Tệp CSV', '*.csv')])
        if not selected:
            return False
        source = Path(selected)
        problem = input_problem(source)
        if problem:
            self.review_status.set(problem)
            return False
        self.input_path = source
        self.input_text.set(str(source))
        return True

    def open_review(self):
        if self.running or self.output_path is None:
            return
        if self.review_window is not None and self.review_window.winfo_exists():
            self.review_window.lift()
            self.refresh_review()
            return
        window = self.review_window = tk.Toplevel(self.root)
        window.title('Duyệt dữ liệu chờ kiểm tra')
        window.geometry('1040x680')
        window.minsize(760, 540)
        window.columnconfigure(0, weight=1)
        window.rowconfigure(1, weight=3)
        window.rowconfigure(2, weight=2)
        header = ttk.Frame(window, padding=(16, 12))
        header.grid(row=0, column=0, sticky='ew')
        header.columnconfigure(1, weight=1)
        ttk.Label(header, text='Tên / mã người duyệt').grid(row=0, column=0, sticky='w')
        self.reviewer = tk.StringVar(value='')
        ttk.Entry(header, textvariable=self.reviewer, width=18).grid(row=0, column=1, sticky='w', padx=(8, 0))
        ttk.Label(header, text='Giữ Ctrl / Shift để chọn nhiều dòng. Chọn một dòng để đọc đầy đủ bên dưới.').grid(row=1, column=0, columnspan=2, sticky='w', pady=(8, 0))
        table = ttk.Frame(window, padding=(16, 0))
        table.grid(row=1, column=0, sticky='nsew')
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.review_tree = ttk.Treeview(table, columns=('text', 'reason'), show='headings', selectmode='extended')
        self.review_tree.heading('text', text='Nội dung đã làm sạch')
        self.review_tree.heading('reason', text='Lý do cần duyệt')
        self.review_tree.column('text', width=600, minwidth=260)
        self.review_tree.column('reason', width=330, minwidth=180)
        self.review_tree.grid(row=0, column=0, sticky='nsew')
        scroll = ttk.Scrollbar(table, orient='vertical', command=self.review_tree.yview)
        scroll.grid(row=0, column=1, sticky='ns')
        self.review_tree.configure(yscrollcommand=scroll.set)
        self.review_tree.bind('<<TreeviewSelect>>', self.show_review_detail)
        self.review_tree.bind('<Control-a>', self.select_all_reviews)
        self.review_detail = tk.Text(window, wrap='word', height=9, state='disabled', font=('Segoe UI', 10))
        self.review_detail.grid(row=2, column=0, sticky='nsew', padx=16, pady=12)
        footer = ttk.Frame(window, padding=(16, 0, 16, 14))
        footer.grid(row=3, column=0, sticky='ew')
        footer.columnconfigure(0, weight=1)
        controls = ttk.Frame(footer)
        controls.grid(row=0, column=0, sticky='w')
        self.decision_buttons = []
        for index, (label, value) in enumerate((('Giữ dòng đã chọn', 'KEEP'), ('Loại dòng đã chọn', 'DROP'), ('Để sau', 'ESCALATE'))):
            button = ttk.Button(controls, text=label, command=lambda v=value: self.submit_batch(v))
            button.grid(row=0, column=index, padx=(0, 8))
            self.decision_buttons.append(button)
        ttk.Button(controls, text='Chọn tất cả', command=self.select_all_reviews).grid(row=0, column=3)
        self.review_status = tk.StringVar()
        label = ttk.Label(footer, textvariable=self.review_status, wraplength=960, justify='left')
        label.grid(row=1, column=0, sticky='ew', pady=(10, 0))
        footer.bind('<Configure>', lambda e: label.configure(wraplength=max(200, e.width-32)))
        self.refresh_review()

    def refresh_review(self):
        try:
            self.review_rows = {r['row_ref']: r for r in read_review_rows(self.output_path / 'can_duyet.csv')}
        except (OSError, KeyError, csv.Error, InputError):
            self.review_status.set('Không đọc được can_duyet.csv. Hãy chạy lại CSV đầu vào.')
            for button in self.decision_buttons:
                button.state(['disabled'])
            return
        self.review_tree.delete(*self.review_tree.get_children())
        for ref, row in self.review_rows.items():
            self.review_tree.insert('', 'end', iid=ref, values=(row['cleaned_text'], (row.get('review_reason') or explain_reasons(row['reasons']))))
        self.show_review_detail()
        for button in self.decision_buttons:
            button.state(['!disabled'] if self.review_rows else ['disabled'])
        self.review_status.set(f"Còn {len(self.review_rows)} dòng cần duyệt. " + self.status.get().replace('\n', ' '))

    def select_all_reviews(self, event=None):
        if not self.running:
            self.review_tree.selection_set(self.review_tree.get_children())
        return 'break'

    def show_review_detail(self, event=None):
        selection = self.review_tree.selection()
        text = 'Chọn dòng trong danh sách để xem nội dung trước và sau xử lý.'
        if selection and selection[0] in self.review_rows:
            row = self.review_rows[selection[0]]
            text = (f"Đang chọn {len(selection)} dòng. Chi tiết: {row['row_ref']}\n"
                    f"Trước xử lý (đã ẩn danh): {row['original_text']}\n\n"
                    f"Bản nhẹ: {row['cleaned_text']}\n\nBản nặng: {row['analysis_text']}\n\n"
                    f"Cần kiểm tra: {(row.get('review_reason') or explain_reasons(row['reasons']))}\nViết tắt: {row.get('teencode_uncertain', '')}")
        self.review_detail.configure(state='normal')
        self.review_detail.delete('1.0', 'end')
        self.review_detail.insert('1.0', text)
        self.review_detail.configure(state='disabled')

    def submit_batch(self, decision):
        if self.running:
            return
        selected = self.review_tree.selection()
        if not selected:
            self.review_status.set('Hãy chọn ít nhất một dòng cần duyệt.')
            return
        if not self.reviewer.get().strip():
            self.review_status.set('Hãy nhập tên hoặc mã người duyệt, ví dụ Nam lê hoặc TV1.')
            return
        if self.link_review_source():
            self.start(batch=(self.output_path, {ref: decision for ref in selected}, self.reviewer.get().strip()))

    def open_output(self):
        if self.output_path is not None:
            try:
                os.startfile(self.output_path)
            except OSError:
                messagebox.showerror(TITLE, f'Không mở được thư mục kết quả.\n{self.output_path}', parent=self.root)

    def close(self):
        if self.running:
            self.status.set('Đang làm sạch CSV. Có thể đóng cửa sổ sau khi xử lý xong.')
        else:
            self.root.destroy()


if __name__ == '__main__':
    window = tk.Tk()
    CleanerApp(window)
    window.mainloop()
