# ui/lyric_animator.py

class LyricAnimator:
    """
    Disabled animation handler to prevent application malfunctions.
    Provides dummy methods to maintain backward compatibility with all calling panels.
    """
    def __init__(self, target_label=None, *args, **kwargs):
        self.target_label = target_label
        # Tracks the current lyric font size so dashboard_panel's
        # set_lyric_font_size()/get_lyric_font_size() have something to
        # read/write. 24 matches the label's initial QFont size.
        self._base_size = 24

    def start_animation(self, *args, **kwargs):
        pass

    def stop_animation(self, *args, **kwargs):
        pass

    def update(self, *args, **kwargs):
        pass

    def set_base_font_size(self, size):
        self._base_size = size

    def set_text(self, text, animate=True, *args, **kwargs):
        """Updates target label text immediately without applying animation effects."""
        if self.target_label and hasattr(self.target_label, "setText"):
            self.target_label.setText(str(text))