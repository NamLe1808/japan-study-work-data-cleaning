import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from text_classification.classifier import load_predictions
from text_classification.context_ai import AI_VERSION, parse_scores
from text_classification.gui import ClassifierApp, DIRECTORY
from text_classification.tests.test_context_ai import assessments


class GuiTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.app = ClassifierApp(self.root)

    def open_sample(self):
        self.app.process(DIRECTORY / 'sample_input.csv')
        self.app.check_result()
        self.root.update()

    def test_sample_classification_human_correction_save_and_resume(self):
        self.open_sample()
        app = self.app
        self.assertEqual(len(app.rows), 7)
        self.assertEqual(app.rows[0]['label'], 'Motivation')
        app.choice.set('Purpose — Mục tiêu muốn đạt')
        app.confirm()
        self.assertEqual(app.rows[0]['label'], 'Purpose')
        self.assertEqual(app.rows[0]['predicted_label'], 'Motivation')
        self.assertEqual(app.rows[0]['review_status'], 'confirmed')
        with TemporaryDirectory() as temporary:
            with patch('text_classification.gui.filedialog.askdirectory', return_value=temporary):
                app.save()
            self.assertFalse(app.dirty)
            saved = app.output_path / 'predictions.csv'
            self.assertEqual(load_predictions(saved)[0]['label'], 'Purpose')
            with patch('text_classification.gui.filedialog.askopenfilename', return_value=str(saved)):
                app.resume()
            self.assertEqual(app.rows[0]['review_status'], 'confirmed')
            self.assertEqual(app.rows[0]['label'], 'Purpose')

    def test_edit_label_cell_and_resave_reopened_snapshot(self):
        self.open_sample()
        self.root.deiconify()
        self.root.update()
        app = self.app
        with TemporaryDirectory() as temporary, patch(
                'text_classification.gui.filedialog.askdirectory', return_value=temporary):
            app.save()
            saved = app.output_path / 'predictions.csv'
            old_contents = saved.read_bytes()
            with patch('text_classification.gui.filedialog.askopenfilename', return_value=str(saved)):
                app.resume()
            item = '0'
            x, y, width, height = app.tree.bbox(item, 'label')
            with patch.object(app.label_menu, 'tk_popup') as popup:
                self.assertEqual(app.edit_label_cell(SimpleNamespace(x=x + width // 2, y=y + height // 2)), 'break')
                popup.assert_called_once()
            app.label_menu.invoke(2)  # Purpose
            self.assertEqual(app.tree.set(item, 'label'), 'Purpose')
            self.assertEqual(app.tree.selection(), (item,))
            self.assertEqual(app.rows[0]['predicted_label'], 'Motivation')
            self.assertEqual(app.rows[0]['review_status'], 'confirmed')
            self.assertTrue(app.dirty)

            app.save()
            self.assertEqual(saved.read_bytes(), old_contents)
            self.assertFalse(app.dirty)
            with (app.output_path / 'verified_labels.csv').open(encoding='utf-8-sig', newline='') as handle:
                self.assertEqual(list(csv.DictReader(handle)), [{'record_id': app.rows[0]['record_id'], 'label': 'Purpose'}])
            original_summary = json.loads(saved.with_name('summary.json').read_text(encoding='utf-8'))
            new_summary = json.loads((app.output_path / 'summary.json').read_text(encoding='utf-8'))
            for field in ('source_path', 'source_sha256'):
                self.assertEqual(new_summary[field], original_summary[field])
            self.assertEqual(load_predictions(app.output_path / 'predictions.csv')[0]['label'], 'Purpose')

    def test_review_filter_and_outside_taxonomy_do_not_force_a_label(self):
        self.open_sample()
        app = self.app
        app.filter.set('Cần xem lại')
        app.refresh()
        pending = sum(r['review_status'] == 'needs_review' for r in app.rows)
        self.assertEqual(len(app.tree.get_children()), pending)
        item = app.tree.selection()[0]
        self.assertTrue(all(value.endswith('%') for value in app.tree.item(item, 'values')[1:4]))
        self.assertIn('Motivation', app.detail.get('1.0', '2.0'))
        self.assertIn('Chưa gán nhãn', app.detail.get('1.0', 'end'))
        self.assertIn(app.rows[int(item)]['reason'], app.detail.get('1.0', 'end'))
        self.assertEqual(app.choice.get(), 'Cần xem lại')
        app.skip_button.invoke()
        self.assertEqual(app.rows[int(item)]['label'], '')
        self.assertEqual(app.rows[int(item)]['review_status'], 'outside_taxonomy')
        self.assertEqual(len(app.tree.get_children()), pending - 1)
        self.assertNotIn('disabled', app.learn_button.state())
        app.learn_button.invoke()
        self.assertEqual(app.rows[int(item)]['review_status'], 'outside_taxonomy')
        self.assertIn('1 dòng', app.status.get())

    def test_category_filter_selects_and_confirms_only_visible_rows(self):
        self.open_sample()
        app = self.app
        for label in ('Motivation', 'Purpose', 'Preparation'):
            app.filter.set(label)
            app.refresh()
            visible = app.tree.get_children()
            self.assertTrue(visible)
            self.assertTrue(all(label in app.rows[int(item)]['label'].split(' + ') for item in visible))

        app.select_all_button.invoke()
        self.assertEqual(app.tree.selection(), app.tree.get_children())
        self.assertGreater(len(app.tree.selection()), 1)
        self.assertTrue(app.confirm_button.instate(['!disabled']))
        app.bulk_confirm_button.invoke()
        preparation = [r for r in app.rows if r['label'] == 'Preparation']
        self.assertTrue(all(r['review_status'] == 'confirmed' for r in preparation))
        self.assertTrue(all(r['review_status'] != 'confirmed' for r in app.rows if r['label'] != 'Preparation'))
        with TemporaryDirectory() as temporary, patch(
                'text_classification.gui.filedialog.askdirectory', return_value=temporary):
            app.save()
            with (app.output_path / 'verified_labels.csv').open(encoding='utf-8-sig', newline='') as handle:
                self.assertEqual(
                    list(csv.DictReader(handle)),
                    [{'record_id': r['record_id'], 'label': 'Preparation'} for r in preparation],
                )

    def test_bulk_confirmation_keeps_existing_labels_and_skips_rows_pending_review(self):
        self.open_sample()
        app = self.app
        pending = next(str(i) for i, row in enumerate(app.rows) if row['review_status'] == 'needs_review')
        untouched = next(str(i) for i, row in enumerate(app.rows) if row['label'] == 'Preparation')
        selection = ('0', '1', pending)
        app.tree.selection_set(selection)
        app.show_selected()
        app.bulk_confirm_button.invoke()
        self.assertEqual([app.rows[i]['label'] for i in (0, 1)], ['Motivation', 'Purpose'])
        self.assertTrue(all(app.rows[i]['review_status'] == 'confirmed' for i in (0, 1)))
        self.assertEqual(app.rows[int(pending)]['review_status'], 'needs_review')
        self.assertEqual(app.rows[int(untouched)]['review_status'], 'unconfirmed')
        self.assertEqual(app.tree.selection(), selection)
        self.assertIn('Đã xác nhận nhãn của 2 dòng', app.status.get())

    def test_bulk_edit_pending_rows_survives_save_and_resume(self):
        self.open_sample()
        app = self.app
        before = [dict(r) for r in app.rows]
        app.filter.set('Cần xem lại')
        app.refresh()
        app.select_visible()
        selected = {int(i) for i in app.tree.selection()}
        self.assertGreater(len(selected), 1)
        app.confirm_button.invoke()  # No shared label chosen yet.
        self.assertEqual(app.rows, before)
        app.choice.set('Purpose — Mục tiêu muốn đạt')
        app.confirm_button.invoke()
        self.assertFalse(app.tree.get_children())
        with TemporaryDirectory() as temp, patch('text_classification.gui.filedialog.askdirectory', return_value=temp):
            app.save()
            resumed = load_predictions(app.output_path / 'predictions.csv')
            for i, row in enumerate(resumed):
                if i in selected:
                    self.assertEqual((row['label'], row['review_status']), ('Purpose', 'confirmed'))
                    self.assertEqual(row['predicted_label'], before[i]['predicted_label'])
                else:
                    self.assertEqual(row, before[i])
            with (app.output_path / 'verified_labels.csv').open(encoding='utf-8-sig', newline='') as handle:
                self.assertEqual({r['record_id'] for r in csv.DictReader(handle)}, {before[i]['record_id'] for i in selected})

    def test_f2_edits_all_selected_rows(self):
        self.open_sample()
        app = self.app
        self.root.deiconify()
        self.root.update()
        app.tree.selection_set(('0', '1'))
        app.tree.focus('1')
        with patch.object(app.label_menu, 'tk_popup'):
            self.assertEqual(app.edit_selected_label(None), 'break')
        app.label_menu.invoke(2)  # Purpose
        self.assertEqual(app.tree.selection(), ('0', '1'))
        self.assertTrue(all((r['label'], r['review_status']) == ('Purpose', 'confirmed') for r in app.rows[:2]))

    def test_invalid_input_preserves_existing_work(self):
        self.open_sample()
        old_rows = self.app.rows
        self.app.process(Path('missing-file.csv'))
        self.app.check_result()
        self.assertIs(self.app.rows, old_rows)
        self.assertIn('Không đọc được', self.app.status.get())

    def test_existing_ai_updates_in_place_and_displays_progress_summary(self):
        self.open_sample()
        app = self.app
        app.filter.set('Cần xem lại')
        app.refresh()
        row_index = int(app.tree.selection()[0])

        def mocked_ai(rows, progress):
            updated = [dict(row) for row in rows]
            updated[row_index]['rule_version'] = AI_VERSION
            progress(1, 1)
            return updated, 1, ''

        with patch('text_classification.gui.review_with_ai', side_effect=mocked_ai):
            app.process_ai(app.source_path, app.rows, app.source_digest, existing=True)
            app.check_result()
        self.assertEqual(app.filter.get(), 'Cần xem lại')
        self.assertEqual(app.rows[row_index]['rule_version'], AI_VERSION)
        self.assertIn('AI đã đọc 1 dòng', app.status.get())

    def test_review_detail_shows_four_scores_and_reason(self):
        self.open_sample()
        app = self.app
        app.filter.set('Cần xem lại')
        app.refresh()
        item = app.tree.selection()[0]
        self.assertIn('Ngoài phạm vi ', app.detail.get('1.0', 'end'))
        prediction = parse_scores(assessments([0, -2, -6, 12]))
        app.rows[int(item)].update(prediction)
        app.refresh(item)
        detail = app.detail.get('1.0', 'end')
        self.assertIn(f"Motivation {prediction['motivation_pct']}%", detail)
        self.assertIn(f"Ngoài phạm vi {prediction['outside_scope_pct']}%", detail)
        self.assertIn('Ngoài phạm vi dẫn đầu', detail)
        self.assertNotIn('Chưa rõ ý', detail)

    def test_completion_freezes_duration_for_saving(self):
        app = self.app
        with patch('text_classification.gui.perf_counter', side_effect=[10, 11.25, 11.25, 11.25]):
            app.set_busy(True)
            app.process(DIRECTORY / 'sample_input.csv')
            app.check_result()
        self.assertEqual(app.processing_seconds, 1.25)
        self.assertIn('1.2 giây', app.run_clock.get())

    def test_save_failure_and_unsaved_work_guard(self):
        self.open_sample()
        with patch('text_classification.gui.messagebox.askyesno', return_value=False):
            self.assertFalse(self.app.allow_replace())
        with TemporaryDirectory() as temporary:
            with patch('text_classification.gui.filedialog.askdirectory', return_value=temporary), patch('text_classification.gui.save_snapshot', side_effect=OSError('disk full')):
                self.app.save()
        self.assertTrue(self.app.dirty)
        self.assertIsNone(self.app.output_path)

    def test_buttons_and_panels_fit_at_minimum_window_size(self):
        self.open_sample()
        self.root.geometry('840x680')
        self.root.deiconify()
        self.root.update()
        for button in self.app.buttons + [self.app.confirm_button, self.app.next_button, self.app.folder_button,
                                         self.app.select_all_button, self.app.bulk_confirm_button]:
            self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth())
            self.assertLessEqual(button.winfo_rootx() + button.winfo_width(), self.root.winfo_rootx() + self.root.winfo_width())
        panel = self.app.tree.master.master
        children = sorted((w for w in panel.winfo_children() if w.winfo_manager() == 'grid'),
                          key=lambda w: int(w.grid_info()['row']))
        for before, after in zip(children, children[1:]):
            self.assertLessEqual(before.winfo_y() + before.winfo_height(), after.winfo_y())


if __name__ == '__main__':
    unittest.main()
