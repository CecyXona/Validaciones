# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError

class ResConfigSettings(models.TransientModel):
    """Extension of res.config.settings to add warehouse productivity configuration.
    Adds picking time per unit and expected units per hour fields, with validation and UI feedback.
    """

    _inherit = "res.config.settings"

    picking_seconds_per_unit = fields.Float(
        string="Picking Time per Unit (seconds)",
        default=30.0,
        config_parameter="warehouse_productivity.picking_seconds_per_unit",
        help="Standard time in seconds expected to pick one unit."
    )
    expected_units_per_hour = fields.Float(
        string="Expected Units per Hour",
        compute="_compute_expected_units_per_hour",
        readonly=True,
        help="Theoretical number of units that should be picked per hour."
    )

    @api.depends("picking_seconds_per_unit")
    def _compute_expected_units_per_hour(self):
        """Compute expected units per hour based on picking_seconds_per_unit."""
        for rec in self:
            if rec.picking_seconds_per_unit and rec.picking_seconds_per_unit > 0:
                rec.expected_units_per_hour = 3600.0 / rec.picking_seconds_per_unit
            else:
                rec.expected_units_per_hour = 0.0

    @api.onchange("picking_seconds_per_unit")
    def _onchange_picking_seconds_per_unit(self):
        """Show warning if picking_seconds_per_unit is zero or negative."""
        if self.picking_seconds_per_unit is not None and self.picking_seconds_per_unit <= 0:
            return {
                    "warning": {
                        "title": self.env._("Invalid Value"),
                        "message": self.env._("Picking Time per Unit must be greater than zero."),
                    }
            }

    @api.constrains("picking_seconds_per_unit")
    def _check_picking_seconds_per_unit(self):
        """Validate that picking_seconds_per_unit is greater than zero.
        Raises:
            ValidationError: If picking_seconds_per_unit is zero or negative.
        """
        for rec in self:
            if rec.picking_seconds_per_unit <= 0:
                    raise ValidationError(self.env._("Picking Time per Unit must be greater than zero."))