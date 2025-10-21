import logging

from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class StockPicking(models.Model):
    handling_method = fields.Selection(
        selection=[
            ("none", "None"),
            ("pallet_jack", "Pallet Jack (includes scaffold/manual)"),
            ("forklift", "Forklift"),
        ],
        string="Handling Method",
        required=False,
        help="Handling method used for this picking: None, Pallet Jack (includes scaffold/manual), or Forklift."
    )
    def action_operator_checkin(self):
        """Register operator check-in timestamp and supervisor.
        Raises:
            UserError: If operator or handling method is not set, or check-in already exists.
        """
        self.ensure_one()
        if not self.operator_id:
            raise UserError(_("You must assign an operator before check-in."))
        if not self.handling_method:
            raise UserError(_("You must select a Handling Method before check-in."))
        if self.operator_check_in:
            raise UserError(_("Operator check-in already registered."))
        self.operator_check_in = fields.Datetime.now()
        self.supervisor_id = self.env.user.id
        return True

    def action_operator_checkout(self):
        """Register operator check-out timestamp and trigger productivity calculations.
        Raises:
            UserError: If check-in is not set, or check-out already exists.
        """
        self.ensure_one()
        if not self.operator_check_in:
            raise UserError(_("Operator check-in must be registered before check-out."))
        if self.operator_check_out:
            raise UserError(_("Operator check-out already registered."))
        # Register check-out timestamp
        self.operator_check_out = fields.Datetime.now()

        # If all move_line_ids.qty_done are zero, copy planned quantities for immediate result
        for move in self.move_ids:
            if not move.move_line_ids:
                continue
            lines = move.move_line_ids.filtered(lambda l: l.state not in ["cancel"])
            any_done = any([bool(l.qty_done) and float(l.qty_done) > 0 for l in lines])
            if not any_done:
                total_lines = len(lines)
                if total_lines == 0:
                    continue
                try:
                    planned_total = float(move.product_uom_qty or 0.0)
                except Exception:
                    planned_total = 0.0
                if planned_total <= 0:
                    planned_total = 0.0
                per_line = planned_total / total_lines if total_lines else 0.0
                for ln in lines:
                    if not ln.qty_done:
                        try:
                            ln.write({"qty_done": per_line})
                        except Exception:
                            ln.qty_done = per_line

        # Recompute and write to DB
        self._compute_products_picked_count()
        self._compute_productivity_metrics()
        self._compute_operator_duration()
        return True
    # ------------------------------------------------------------
    # COMPUTED METHODS & CONSTRAINTS
    # ------------------------------------------------------------

    @api.depends('operator_check_in', 'operator_check_out')
    def _compute_operator_duration(self):
        for rec in self:
            if rec.operator_check_in and rec.operator_check_out:
                duration = (rec.operator_check_out - rec.operator_check_in).total_seconds() / 3600.0
                rec.operator_duration = max(duration, 0)
            else:
                rec.operator_duration = 0.0

    @api.depends('move_ids.product_uom_qty')
    def _compute_products_to_pick_count(self):
        for rec in self:
            moves = rec.move_ids.filtered(lambda m: m.state not in ['cancel', 'done'])
            rec.products_to_pick_count = sum(moves.mapped('product_uom_qty'))

    @api.depends('move_line_ids.qty_done')
    def _compute_products_picked_count(self):
            for rec in self:
                lines = rec.move_line_ids.filtered(lambda l: l.state not in ['cancel'])
                qtys = lines.mapped('qty_done')
                rec.products_picked_count = sum(qtys)

    @api.depends('products_to_pick_count', 'products_picked_count', 'operator_duration', 'operator_check_out', 'operator_check_in', 'picking_type_id.enable_productivity_tracking')
    def _compute_productivity_metrics(self):
        param = self.env['ir.config_parameter'].sudo().get_param('warehouse.theoretical_seconds_per_unit')
        try:
            theoretical_seconds_per_unit = float(param) if param else 60.0
        except Exception:
            theoretical_seconds_per_unit = 60.0
        # Asegura que el mínimo por producto sea 60 segundos
        if theoretical_seconds_per_unit < 60.0:
            theoretical_seconds_per_unit = 60.0
        for rec in self:
            rec.theoretical_time_seconds = rec.products_to_pick_count * theoretical_seconds_per_unit
            # Calcula productividad teórica y real en productos por hora
            theoretical_productivity_per_hour = (rec.products_to_pick_count / rec.theoretical_time_seconds * 3600) if rec.theoretical_time_seconds else 0.0
            real_productivity_per_hour = (rec.products_picked_count / rec.operator_duration) if rec.operator_duration else 0.0
            rec.theoretical_productivity = theoretical_productivity_per_hour
            rec.real_productivity = real_productivity_per_hour
            rec.productivity_percentage = (real_productivity_per_hour / theoretical_productivity_per_hour * 100) if theoretical_productivity_per_hour else 0.0
            pct = rec.productivity_percentage
            if pct >= 120:
                rec.efficiency_rating = 'excellent'
            elif pct >= 100:
                rec.efficiency_rating = 'good'
            elif pct >= 80:
                rec.efficiency_rating = 'average'
            else:
                rec.efficiency_rating = 'poor'

    @api.depends('picking_type_id.enable_productivity_tracking')
    def _compute_productivity_tracking_enabled(self):
        for rec in self:
            rec.productivity_tracking_enabled = bool(rec.picking_type_id.enable_productivity_tracking)

    @api.constrains('operator_check_in', 'operator_check_out')
    def _check_checkout_after_checkin(self):
        for rec in self:
            if rec.operator_check_out and rec.operator_check_in and rec.operator_check_out < rec.operator_check_in:
                raise UserError(_('Operator check-out cannot be before check-in.'))

    def write(self, vals):
        if 'operator_check_out' in vals and not (vals.get('operator_check_in') or self.operator_check_in):
            raise UserError(_("Cannot set check-out without check-in."))
        # Prevent changing operator_id or handling_method after check-in
        if ("operator_id" in vals or "handling_method" in vals):
            for rec in self:
                if rec.operator_check_in:
                    raise UserError("You cannot modify Operator or Handling Method after check-in.")
        return super().write(vals)

    def create(self, vals):
        if 'operator_check_out' in vals and not vals.get('operator_check_in'):
            raise UserError(_('Cannot set check-out without check-in.'))
        return super().create(vals)
    """Inherit StockPicking"""

    _inherit = "stock.picking"

    # ------------------------------------------------------------
    # FIELDS
    # ------------------------------------------------------------

    # New fields
    suitable_product_ids = fields.Many2many(
        comodel_name="product.product",
        compute="_compute_suitable_product_ids",
    )
    suitable_location_dest_ids = fields.Many2many(
        comodel_name="stock.location",
        compute="_compute_suitable_location_dest_ids",
    )
    suitable_location_ids = fields.Many2many(
        comodel_name="stock.location",
        compute="_compute_suitable_location_ids",
    )
    tracker_id = fields.Many2one(
        comodel_name="stock.picking.tracker",
        copy=False,
        tracking=True,
        help="Route tracker record that manages this transfer as part of a delivery route.",
    )
    vehicle_id = fields.Many2one(
        related="tracker_id.vehicle_id",
        store=True,
        readonly=True,
    )
    odometer_done = fields.Float(
        string="Odometer Done",
        tracking=True,
        help="Odometer which the transfer has been processed.",
    )
    odometer_done_uom_id = fields.Many2one(
        related="vehicle_id.odometer_uom_id",
        comodel_name="uom.uom",
        string="Odometer Unit",
        store=True,
        readonly=True,
        help="Unit of measurement for the odometer, coming from the vehicle.",
    )
    fuel_done = fields.Float(
        string="Fuel Done",
        tracking=True,
        help="Fuel level percentage which the transfer has been processed.",
    )
    waiting_warning = fields.Text(
        compute="_compute_waiting_warning",
    )
    show_purchase_lines = fields.Boolean(
        compute="_compute_show_purchase_lines",
    )
    show_sale_lines = fields.Boolean(
        compute="_compute_show_sale_lines",
    )
    show_mark_as_todo = fields.Boolean(
        compute="_compute_custom_permissions",
    )
    show_validate = fields.Boolean(
        compute="_compute_custom_permissions",
    )
    require_responsible = fields.Boolean(
        related="picking_type_id.require_responsible",
        store=False,
        readonly=True,
    )

    # Productivity Tracking Fields
    operator_id = fields.Many2one(
        comodel_name="hr.employee",
        string="Operator",
        domain="[('department_id.name', '=', 'Operations')]",
        help="Operator assigned to this picking."
    )
    supervisor_id = fields.Many2one(
        comodel_name="res.users",
        string="Supervisor",
        help="Supervisor who authorized or validated the picking."
    )
    operator_check_in = fields.Datetime(
        string="Operator Check-In",
        readonly=True,
        copy=False,
        help="Timestamp when operator started the picking."
    )
    operator_check_out = fields.Datetime(
        string="Operator Check-Out",
        readonly=True,
        copy=False,
        help="Timestamp when operator finished the picking."
    )
    operator_duration = fields.Float(
        string="Operator Duration (hours)",
        compute="_compute_operator_duration",
        store=True,
        readonly=True,
        help="Duration in hours between check-in and check-out."
    )
    products_to_pick_count = fields.Float(
        string="Products to Pick",
        compute="_compute_products_to_pick_count",
        store=True,
        readonly=True,
        help="Total products to pick (reserved quantity)."
    )
    products_picked_count = fields.Float(
        string="Products Picked",
        compute="_compute_products_picked_count",
        store=True,
        readonly=True,
        help="Total products picked (done quantity)."
    )
    theoretical_time_seconds = fields.Float(
        string="Theoretical Time (sec)",
        compute="_compute_productivity_metrics",
        store=True,
        readonly=True,
        help="Theoretical time in seconds to complete picking."
    )
    theoretical_productivity = fields.Float(
        string="Theoretical Productivity",
        compute="_compute_productivity_metrics",
        store=True,
        readonly=True,
        help="Theoretical productivity (units/sec or preferred unit)."
    )
    real_productivity = fields.Float(
        string="Real Productivity",
        compute="_compute_productivity_metrics",
        store=True,
        readonly=True,
        help="Real productivity (units/hour or preferred unit)."
    )
    productivity_percentage = fields.Float(
        string="Productivity %",
        compute="_compute_productivity_metrics",
        store=True,
        readonly=True,
        help="Productivity percentage (real/theoretical * 100)."
    )
    efficiency_rating = fields.Selection(
        selection=[
            ("excellent", "Excellent (≥120%)"),
            ("good", "Good (100-119%)"),
            ("average", "Average (80-99%)"),
            ("poor", "Poor (<80%)"),
        ],
            string="Efficiency Rating",
            compute="_compute_productivity_metrics",
            store=True,
            readonly=True,
            help="Efficiency rating based on productivity percentage.",
        )
    productivity_tracking_enabled = fields.Boolean(
        related="picking_type_id.enable_productivity_tracking",
        store=False,
        readonly=True,
        help="Indicates if productivity tracking is enabled for this picking, inherited from its operation type."
    )

    # -------------------------------------------------------------------------
    # COMPUTE METHODS
    # -------------------------------------------------------------------------

    def _compute_custom_permissions(self):
        for picking in self:
            vals = picking._prepare_compute_custom_permissions()
            picking.update(vals)

    @api.depends("state")
    def _compute_waiting_warning(self):
        for picking in self:
            picking.waiting_warning = (
                _(
                    "All products could not be reserved. Click on the 'Check Availability' button to try to "
                    "reserve products."
                )
                if picking.state == "confirmed"
                else ""
            )

    @api.depends("picking_type_id", "state")
    def _compute_suitable_location_dest_ids(self):
        self.suitable_location_dest_ids = self.env["stock.location"].search(
            [("usage", "=", "internal")]
        )
        for picking in self.filtered(
            lambda p: p.state not in ("cancel", "done")
            and p.picking_type_id.code in ("internal", "incoming")
        ):
            self.suitable_location_dest_ids = self.suitable_location_dest_ids.filtered(
                lambda location: location.warehouse_id
                == picking.picking_type_id.warehouse_id
            )

    @api.depends("picking_type_id", "state")
    def _compute_suitable_location_ids(self):
        self.suitable_location_ids = self.env["stock.location"].search(
            [("usage", "=", "internal")]
        )
        for picking in self.filtered(
            lambda p: p.state not in ("cancel", "done")
            and p.picking_type_id.code in ("internal", "outgoing")
        ):
            self.suitable_location_ids = self.suitable_location_ids.filtered(
                lambda location: location.warehouse_id
                == picking.picking_type_id.warehouse_id
            )

    @api.depends("picking_type_id", "location_id")
    def _compute_suitable_product_ids(self):
        suitable_product_ids = self.env["product.product"].search(
            [("type", "=", "consu")]
        )
        for picking in self.filtered(
            lambda p: p.state not in ("cancel", "done")
            and p.picking_type_id.code in ("internal", "outgoing")
        ):
            code = picking.picking_type_id.code
            if code == "internal":
                suitable_product_ids = suitable_product_ids.filtered(
                    lambda product: product.stock_quant_ids.filtered(
                        lambda quant: quant.location_id.usage == "internal"
                        and quant.location_id == picking.location_id
                    )
                )

            elif code == "outgoing":
                suitable_product_ids = suitable_product_ids.filtered(
                    lambda product: product.stock_quant_ids.filtered(
                        lambda quant: quant.location_id.usage == "internal"
                        and quant.warehouse_id == picking.picking_type_id.warehouse_id
                    )
                )
        self.suitable_product_ids = suitable_product_ids

    @api.depends("group_id")
    def _compute_show_purchase_lines(self):
        for rec in self:
            order = rec.env["purchase.order"].search(
                [("procurement_group_id", "=", rec.group_id.id)]
            )
            to_from_supplier = (
                rec.location_id.usage == "supplier"
                or rec.location_dest_id.usage == "supplier"
            )
            rec.show_purchase_lines = bool(order and to_from_supplier)

    @api.depends("sale_id")
    def _compute_show_sale_lines(self):
        for rec in self:
            to_from_customer = (
                rec.location_dest_id.usage == "customer"
                or rec.location_id.usage == "customer"
            )
            rec.show_sale_lines = bool(rec.sale_id and to_from_customer)

    # -------------------------------------------------------------------------
    # ACTIONS
    # -------------------------------------------------------------------------

    def action_view_purchase_order(self):
        self.ensure_one()
        # Remove default_picking_id to avoid defaults get
        # https://github.com/odoo/odoo/blob/master/addons/stock/models/stock_move.py#L624
        ctx = self.env.context.copy()
        ctx.pop("default_picking_id", False)
        return self.with_context(ctx).purchase_id.get_formview_action()

    def action_view_sale_order(self):
        self.ensure_one()
        # Remove default_picking_id to avoid defaults get
        # https://github.com/odoo/odoo/blob/master/addons/stock/models/stock_move.py#L624
        ctx = self.env.context.copy()
        ctx.pop("default_picking_id", False)
        return self.with_context(ctx).sale_id.get_formview_action()

    def action_view_moves(self):
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "stock.stock_move_action"
        )
        action["domain"] = [("id", "in", self.move_ids.ids)]
        action["context"] = {
            "search_default_future": 1,
            "search_default_by_product": 1,
            "search_default_groupby_picking_type_id": 1,
            "pivot_measures": ["product_uom_qty", "__count__"],
        }
        return action

    def _action_done(self):
        res = super()._action_done()
        for picking in self.filtered(
            lambda p: p.picking_type_id.code == "outgoing" and p.vehicle_id
        ):
            picking._update_gps_tracking_information()
        return res

    def button_validate(self):
        """Override to add responsible validation."""
        for picking in self:
            if picking.require_responsible and not picking.user_id:
                raise UserError(
                    self.env._(
                        "The responsible person is required for %s operations. "
                        "Please specify who is responsible for this %s."
                    )
                    % (
                        picking.picking_type_id.name,
                        (
                            "reception"
                            if picking.picking_type_id.code == "incoming"
                            else "delivery"
                        ),
                    )
                )
        return super().button_validate()

    # backport V17
    def action_draft(self):
        picking_to_reset = self.filtered(lambda p: p.state == "cancel")
        picking_to_reset.do_unreserve()
        picking_to_reset.move_ids.state = "draft"
        picking_to_reset.move_ids.quantity = 0
        picking_to_reset.move_ids.move_line_ids.unlink()

    @api.model
    def _print_deliveryslip(self):
        self._validate_deliveryslip()
        return self.env.ref("stock.action_report_delivery").report_action(self)

    @api.model
    def _print_picking_operation(self):
        self._validate_picking_operation()
        return self.env.ref("stock.action_report_picking").report_action(self)

    def _update_gps_tracking_information(self, date=False):
        gps_tracking_device = self.env["gps.tracking.device"].sudo()
        for picking in self:
            vehicle = picking.vehicle_id
            gps_device = picking.vehicle_id.gps_device_id
            if not gps_device and vehicle:
                gps_device = gps_tracking_device.search(
                    [("asset_id", "=", vehicle.id)], limit=1
                )
            picking.write(
                {
                    "odometer_done": (
                        gps_device.get_odometer(date) if gps_device else 0.0
                    ),
                    "fuel_done": (
                        gps_device.get_fuel_level_percentage(date)
                        if gps_device
                        else 0.0
                    ),
                }
            )

    # -------------------------------------------------------------------------
    # HELPERS
    # -------------------------------------------------------------------------

    def _prepare_compute_custom_permissions(self):
        self.ensure_one()
        show_mark_as_todo = (
            self.state == "draft"
            and self.env.user in self.picking_type_id.can_todo_user_ids
        )
        show_validate = (
            self.state in ("confirmed", "assigned")
            and self.env.user in self.picking_type_id.can_validate_user_ids
        )
        return {
            "show_mark_as_todo": show_mark_as_todo,
            "show_validate": show_validate,
        }

    # ------------------------------------------------------------
    # VALIDATIONS
    # ------------------------------------------------------------

    def _validate_deliveryslip(self):
        invalid_pickings = self.filtered(lambda pick: pick.state != "done")
        if invalid_pickings:
            picking_names = "\n".join(picking.name for picking in invalid_pickings)
            raise UserError(
                _(
                    "Following pickings are not valid to print their delivery slip: \n%s",
                    picking_names,
                )
            )
        return True

    def _validate_picking_operation(self):
        invalid_pickings = self.filtered(
            lambda pick: pick.state != "assigned"
            and not (
                pick.state == "confirmed"
                and pick.move_ids.filtered(
                    lambda sm: sm.state in ["partially_available", "assigned"]
                )
            )
        )
        if invalid_pickings:
            picking_names = "\n".join(picking.name for picking in invalid_pickings)
            raise UserError(
                _(
                    "Following pickings are not valid to print their picking operation: \n%s",
                    picking_names,
                )
            )
        return True
