'use strict';
'require form';
'require view';

return view.extend({
	render: function() {
		var m = new form.Map('yi_schedule', _('Internetometer schedule'),
			_('Scheduled tests use the router clock. If a test is already running, the slot is skipped.'));
		var s = m.section(form.NamedSection, 'main', 'schedule');
		var o = s.option(form.Flag, 'enabled', _('Enable scheduled tests'));
		o.rmempty = false;

		o = s.option(form.ListValue, 'frequency', _('Frequency'));
		o.value('daily', _('Daily'));
		o.value('hourly', _('Hourly'));
		o.default = 'daily';

		function timeField(name, label, count, defaultValue) {
			var field = s.option(form.ListValue, name, label);
			for (var i = 0; i < count; i++) {
				var value = ('0' + i).slice(-2);
				field.value(value);
			}
			field.default = defaultValue;
			return field;
		}
		timeField('hour', _('Hour'), 24, '03').depends('frequency', 'daily');
		timeField('minute', _('Minute'), 60, '00');

		function credential(name, label, channel, password) {
			var field = s.option(form.Value, name, label);
			field.depends(channel, '1');
			field.retain = true;
			field.rmempty = false;
			field.password = password;
			return field;
		}
		s.option(form.Flag, 'telegram', _('Send results to Telegram'));
		credential('telegram_token', _('Bot token'), 'telegram', true);
		credential('telegram_chat', _('Chat ID'), 'telegram', false);
		s.option(form.Flag, 'gotify', _('Send results to Gotify'));
		o = credential('gotify_url', _('Gotify server URL'), 'gotify', false);
		o.placeholder = 'https://gotify.example.org';
		o.validate = function(section, value) {
			return /^https?:\/\/[^\s/?#@]+(?:\/[^\s?#]*)?$/.test(value) || _('Enter an HTTP or HTTPS server URL.');
		};
		credential('gotify_token', _('Application token'), 'gotify', true);
		return m.render();
	}
});
