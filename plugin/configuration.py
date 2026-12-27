from Components.config import config, ConfigSubsection, ConfigSelection, ConfigYesNo, ConfigText

from . import _


config.plugins.timerplanner = ConfigSubsection()
config.plugins.timerplanner.hide_started = ConfigSelection(default="ended", choices=[
	("false", _("No")),
	("ended", _("Finished")),
	("true", _("Finished and ongoing")),
])
config.plugins.timerplanner.showprogress = ConfigYesNo(default=True)
config.plugins.timerplanner.update_event_status = ConfigYesNo(default=True)
config.plugins.timerplanner.currentservice = ConfigYesNo(default=False)
duration_choices = [("0", _("No limit"))] + [(str(minutes), _("%d min") % minutes) for minutes in range(10, 241, 5)]
config.plugins.timerplanner.durations = ConfigYesNo(default=False)
config.plugins.timerplanner.minimum_duration = ConfigSelection(default="0", choices=duration_choices)
config.plugins.timerplanner.maximum_duration = ConfigSelection(default="0", choices=duration_choices)
config.plugins.timerplanner.showrating = ConfigYesNo(default=False)
config.plugins.timerplanner.extensionsmenu = ConfigYesNo(default=False)
config.plugins.timerplanner.eventmenu = ConfigYesNo(default=False)
config.plugins.timerplanner.channelcontextmenu = ConfigYesNo(default=False)
cfg = config.plugins.timerplanner

class ConfigColor(ConfigText):
	def getMulti(self, selected):
		return ("text", r"\c%08X%s\C" % (int(self.value[1:], 16), self.value[1:]))


cfg.colors = ConfigSubsection()
cfg.colors.base = ConfigColor(default="#D0D0D0", fixed_size=True)
cfg.colors.rating = ConfigColor(default="#0080B0", fixed_size=True)
cfg.colors.ongoing = ConfigColor(default="#B8FFE8", fixed_size=True)
cfg.colors.finished = ConfigColor(default="#808080", fixed_size=True)
cfg.colors.bars = ConfigColor(default="#0080B0", fixed_size=True)
cfg.colors.bars_border = ConfigColor(default="#808080", fixed_size=True)
cfg.colors.current = ConfigColor(default="#A0F0A0", fixed_size=True)
cfg.colors.original = ConfigColor(default="#D060B0", fixed_size=True)
cfg.colors.limits = ConfigColor(default="#6060A0", fixed_size=True)