"""Exercise the ordinary desktop callbacks with real CSV processing."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch

from clean import CHECK_FIELDS, FIELDS, write_csv, read_review_rows
from gui import CleanerApp, DIRECTORY, input_problem


class GuiTest(unittest.TestCase):
    def test_progress_updates_without_publishing_incomplete_output(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = CleanerApp(root)
        app.running = True
        app.report_progress('Làm sạch và ẩn danh', 205, 594)
        with patch.object(root, 'after') as timer:
            app.check_result()
            timer.assert_called_once()
        self.assertIn('205/594', app.status.get())
        self.assertIn('Đã chạy', app.status.get())
        self.assertTrue(app.running)
        self.assertIsNone(app.output_path)

    def setUp(self):
        self.session_dir = TemporaryDirectory()
        self.addCleanup(self.session_dir.cleanup)
        self.session_path = Path(self.session_dir.name) / 'gui_session.json'
        session_patch = patch('gui.SESSION_PATH', self.session_path)
        session_patch.start()
        self.addCleanup(session_patch.stop)

    def test_open_pending_directly_and_apply_in_same_interface(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = CleanerApp(root)
        self.assertNotIn('disabled', app.open_review_file_button.state())
        with TemporaryDirectory() as temp:
            output = Path(temp) / 'initial'
            source = DIRECTORY / 'sample_input.csv'
            app.process(source, output)
            app.check_result()
            pending = output / 'can_duyet.csv'
            app.input_path = None
            app.reset_result()
            with patch('gui.filedialog.askopenfilename', return_value=str(pending)) as picker, patch('gui.messagebox.showinfo') as notice:
                app.choose_review_file()
                self.assertEqual(picker.call_count, 1)
                notice.assert_not_called()
            self.assertEqual(app.input_path, source)
            self.assertEqual(app.output_path, output)
            self.assertTrue(app.review_window.winfo_exists())
            refs = app.review_tree.get_children()
            self.assertTrue(refs)
            app.review_tree.selection_set(refs[0])
            app.reviewer.set('TV1')
            with patch.object(app, 'start') as start:
                app.submit_batch('KEEP')
                start.assert_called_once_with(batch=(output, {refs[0]: 'KEEP'}, 'TV1'))
            reviewed = Path(temp) / 'reviewed'
            app.process(source, reviewed, batch=(output, {refs[0]: 'KEEP'}, 'TV1'))
            app.check_result()
            self.assertEqual(app.output_path, reviewed)
            self.assertNotIn(refs[0], app.review_tree.get_children())
            with (reviewed / 'clean_light.csv').open(encoding='utf-8-sig', newline='') as stream:
                light = {r['record_id'] for r in csv.DictReader(stream)}
            with (reviewed / 'clean_heavy.csv').open(encoding='utf-8-sig', newline='') as stream:
                heavy = {r['record_id'] for r in csv.DictReader(stream)}
            self.assertEqual(light, heavy)
            # A new application resumes the latest successful review, not the old snapshot.
            root2 = tk.Tk()
            root2.withdraw()
            try:
                resumed = CleanerApp(root2)
                with patch('gui.filedialog.askopenfilename') as picker:
                    resumed.resume_review()
                    picker.assert_not_called()
                self.assertEqual(resumed.output_path, reviewed)
                self.assertEqual(resumed.input_path, source)
                self.assertNotIn(refs[0], resumed.review_tree.get_children())
            finally:
                root2.destroy()
            # Old results open without a source. Only saving a decision asks for it.
            (output / 'NOI_BO/input_sources.json').unlink()
            app.input_path = source  # Unrelated current selection must not be reused.
            with patch('gui.filedialog.askopenfilename') as picker:
                app.open_review_file(pending)
                picker.assert_not_called()
            self.assertEqual(app.output_path, output)
            self.assertIsNone(app.input_path)
            app.review_tree.selection_set(app.review_tree.get_children()[0])
            app.reviewer.set('TV1')
            with patch('gui.messagebox.showinfo'), patch('gui.filedialog.askopenfilename', return_value=''), patch.object(app, 'start') as start:
                app.submit_batch('KEEP')
                start.assert_not_called()
            self.assertEqual(app.output_path, output)
            with patch('gui.messagebox.showinfo'), patch('gui.filedialog.askopenfilename', return_value=str(source)), patch.object(app, 'start') as start:
                app.submit_batch('KEEP')
                start.assert_called_once()
            # Choosing this file through the original picker also opens review, not cleaning.
            with patch('gui.filedialog.askopenfilename', return_value=str(pending)), patch.object(app, 'open_review_file') as open_file:
                app.choose_input()
                open_file.assert_called_once_with(pending)
            app.open_review_file(Path(temp) / 'missing' / 'can_duyet.csv')
            self.assertEqual(app.output_path, output)
            self.assertIn('chi_tiet', app.status.get())

    def test_session_failure_and_buttons_fit(self):
        self.session_path.write_text('{broken', encoding='utf-8')
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = CleanerApp(root)
        self.assertFalse(app.last_session)
        self.assertNotIn('disabled', app.open_review_file_button.state())
        self.assertNotIn('disabled', app.load_result_button.state())
        root.deiconify()
        root.update()
        for button in (app.open_review_file_button, app.resume_button, app.load_result_button,
                       app.batch_button, app.review_button, app.run_button, app.open_button):
            self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth())
        root.withdraw()
        with TemporaryDirectory() as temp:
            app.use_sample()
            app.process(app.input_path, Path(temp) / 'good')
            app.check_result()
            saved = self.session_path.read_text(encoding='utf-8')
            app.events.put((None, 'Không ghi được kết quả'))
            app.check_result()
            self.assertEqual(self.session_path.read_text(encoding='utf-8'), saved)
            app.last_session = {'output': str(Path(temp) / 'missing')}
            app.resume_review()
            self.assertEqual(app.output_path, Path(temp) / 'good')
            self.assertIn('Không mở được', app.status.get())

    def test_review_csv_cannot_be_selected_as_raw_or_used_for_batch(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = CleanerApp(root)
        app.use_sample()
        with TemporaryDirectory() as temp:
            output = Path(temp) / 'initial'
            app.process(app.input_path, output)
            app.check_result()
            pending = output / 'can_duyet.csv'
            app.set_input(pending)
            self.assertIsNone(app.input_path)
            self.assertIn('dữ liệu cào gốc', app.status.get())
            self.assertIn('disabled', app.run_button.state())
            self.assertNotIn('disabled', app.load_result_button.state())
            with patch('gui.filedialog.askdirectory', return_value='') as dialog:
                app.load_result()
                dialog.assert_called_once()
            # Defend against a stale selection or file replacement after selection.
            app.input_path = pending
            with patch('gui.Thread') as worker:
                app.start(batch=(output, {}, 'TV1'))
                worker.assert_not_called()
            destination = Path(temp) / 'wrong'
            app.process(pending, destination)
            app.check_result()
            self.assertFalse(destination.exists())
            self.assertIn('phiếu duyệt', app.status.get())
            for path in [output / 'clean_light.csv', output / 'chi_tiet/review_details.csv']:
                self.assertIn('dữ liệu cào gốc', input_problem(path))
            # Correct input enables reopening the existing result without cleaning again.
            app.use_sample()
            with patch('gui.filedialog.askdirectory', return_value=str(output)), patch.object(app, 'open_review') as open_review:
                app.load_result()
                open_review.assert_called_once()
            self.assertEqual(app.output_path, output)
            self.assertNotIn('disabled', app.batch_button.state())

    def test_bulk_selection_repeated_decisions_and_small_window_layout(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = CleanerApp(root)
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / 'input.csv'
            texts = ['Mình muốn học đại học.', 'Chưa đủ tiền', 'Em chỉ cần xin ít víe thôi ạ.']
            write_csv(source, FIELDS, [dict(record_id=str(i), platform='facebook', content_type='comment',
                source_id=str(i), parent_id='123', source_url='https://facebook.com/posts/123',
                published_at='2023-01-01', collected_at='2026-11-22', original_text=t,
                collection_method='manual', permission_basis='public_data', source_type='community')
                for i, t in enumerate(texts)])
            app.set_input(source)
            app.process(source, folder / 'initial')
            app.check_result()
            self.assertIn('Thiếu 500', app.status.get())
            app.open_review()
            window = app.review_window
            window.geometry('760x540')
            root.update()
            children = sorted((w for w in window.winfo_children() if w.winfo_manager() == 'grid'),
                              key=lambda w: int(w.grid_info()['row']))
            for first, second in zip(children, children[1:]):
                self.assertLessEqual(first.winfo_y() + first.winfo_height(), second.winfo_y())
            app.select_all_reviews()
            self.assertEqual(len(app.review_tree.selection()), 3)
            app.submit_batch('KEEP')
            self.assertIn('mã người duyệt', app.review_status.get())
            app.reviewer.set('TV1')
            refs = app.review_tree.get_children()
            app.review_tree.selection_set(refs[:2])
            with patch.object(app, 'start') as start:
                app.submit_batch('KEEP')
                batch = start.call_args.kwargs['batch']
            app.process(source, folder / 'second', batch=batch)
            app.check_result()
            self.assertEqual(len(app.review_tree.get_children()), 1)
            self.assertIn('Thiếu 498', app.status.get())
            app.select_all_reviews()
            with patch.object(app, 'start') as start:
                app.submit_batch('DROP')
                batch = start.call_args.kwargs['batch']
            app.process(source, folder / 'third', batch=batch)
            app.check_result()
            self.assertEqual(len(app.review_tree.get_children()), 0)
            self.assertTrue(all('disabled' in button.state() for button in app.decision_buttons))
            with (folder / 'third' / 'clean_light.csv').open(encoding='utf-8-sig', newline='') as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), 2)
            window.destroy()

    def test_sample_then_review_and_invalid_review_message(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = CleanerApp(root)
        app.use_sample()
        self.assertNotIn('disabled', app.review_button.state())
        with TemporaryDirectory() as tmp:
            original = Path(tmp) / 'original'
            app.process(app.input_path, original)
            app.check_result()
            self.assertEqual(app.output_path, original)
            self.assertIn('18 dòng', app.status.get())
            rows = read_review_rows(original / 'can_duyet.csv')
            target = next(row for row in rows if row['status'] == 'REVIEW')
            target.update(decision='DROP', reviewer='TV2')
            decision_file = Path(tmp) / 'decisions.csv'
            write_csv(decision_file, CHECK_FIELDS, rows)
            with patch('gui.filedialog.askopenfilename', return_value=str(decision_file)), patch.object(app, 'start') as start:
                app.choose_reviews()
                start.assert_called_once_with(decision_file)
            reviewed = Path(tmp) / 'reviewed'
            app.process(DIRECTORY / 'sample_input.csv', reviewed, decision_file)
            app.check_result()
            self.assertEqual(app.output_path, reviewed)
            with (reviewed / 'chi_tiet/da_loai.csv').open(encoding='utf-8-sig', newline='') as stream:
                self.assertIn(target['row_ref'], {row['row_ref'] for row in csv.DictReader(stream)})
            target['run_id'] = 'wrong'
            write_csv(decision_file, CHECK_FIELDS, rows)
            app.process(app.input_path, Path(tmp) / 'bad', decision_file)
            app.check_result()
            self.assertIn('không khớp', app.status.get())
            root.update_idletasks()
            panel = app.review_button.master
            ordered = sorted((w for w in panel.winfo_children() if w.winfo_manager() == 'grid'),
                             key=lambda w: int(w.grid_info()['row']))
            for first, second in zip(ordered, ordered[1:]):
                self.assertLessEqual(first.winfo_y() + first.winfo_height(), second.winfo_y())


if __name__ == '__main__':
    unittest.main()
