import os

from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
)


class YouTubeUploadDialog(QDialog):
    def __init__(self, video_path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Upload to YouTube")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Review the video details before uploading."))

        form = QFormLayout()
        self.title_input = QLineEdit()
        self.title_input.setMaxLength(100)
        self.title_input.setText(os.path.splitext(os.path.basename(video_path))[0])
        form.addRow("Title:", self.title_input)

        self.description_input = QPlainTextEdit()
        self.description_input.setMaximumHeight(120)
        form.addRow("Description:", self.description_input)

        self.visibility_input = QComboBox()
        self.visibility_input.addItem("Private", "private")
        self.visibility_input.addItem("Unlisted", "unlisted")
        self.visibility_input.addItem("Public", "public")
        form.addRow("Visibility:", self.visibility_input)
        layout.addLayout(form)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Ok
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(
            "Upload"
        )
        self.buttons.accepted.connect(self._accept_upload)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def _accept_upload(self):
        if not self.title_input.text().strip():
            QMessageBox.warning(
                self, "Title required", "Enter a title for the YouTube video."
            )
            return
        if len(self.description_input.toPlainText()) > 5000:
            QMessageBox.warning(
                self,
                "Description too long",
                "YouTube video descriptions must be 5000 characters or fewer.",
            )
            return
        self.accept()

    def upload_details(self):
        return (
            self.title_input.text().strip(),
            self.description_input.toPlainText(),
            self.visibility_input.currentData(),
        )
