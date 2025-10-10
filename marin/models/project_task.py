import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

MINUTES_PER_HOUR = 60.0
WORKING_DAYS_PER_WEEK = 6
WEEKS_PER_MONTH = 4
WORKING_DAYS_PER_MONTH = WORKING_DAYS_PER_WEEK * WEEKS_PER_MONTH  # 24
MONTHS_PER_QUARTER = 3
MONTHS_PER_YEAR = 12


class Task(models.Model):
    """Inherit Task."""

    _inherit = "project.task"

    # ------------------------------------------------------------
    # FIELDS
    # ------------------------------------------------------------

    # Used in all project tasks
    lost_reason_id = fields.Many2one(
        comodel_name="project.task.lost.reason",
        string="Lost Reason",
        ondelete="restrict",
        index=True,
        tracking=True,
    )

    # CRM
    expected_revenue = fields.Monetary(
        string="Expected Revenue",
        currency_field="company_currency",
        tracking=True,
    )
    company_currency = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        compute="_compute_company_currency",
        compute_sudo=True,
    )
    referer_partner_id = fields.Many2one(
        comodel_name="res.partner",
        string="Referred By",
        check_company=True,
        index=True,
        tracking=10,
        help="A customer already existing in company",
    )
    # team_id = fields.Many2one(
    #    'crm.team',
    #    'Sales Team',
    #    check_company=True,
    #    index=True,
    #    tracking=True,
    #    compute='_compute_team_id', store=True, precompute=True
    #    ondelete="set null",
    #    readonly=False,
    # )

    # AG
    expected_area = fields.Float(
        string="Expected area",
        tracking=True,
    )
    is_ag_initial = fields.Boolean(
        string="Initial AG task",
        default=False,
    )
    season_id = fields.Many2one(
        comodel_name="date.range",
        string="AG season",
        help="Since every farmer can have several growing seasons the specific one can be selected.",
    )
    sales_features = fields.Boolean(
        related="project_id.sales_features",
        string="Sales Features",
        store=False,
    )

    # ROI Tracking
    kpi_optime_predev_min = fields.Float(
        string="Time Before Development (minutes)",
        help="Estimated time the operation took before development",
    )
    kpi_optime_postdev_min = fields.Float(
        string="Time After Development (minutes)",
        help="Estimated time the operation took after development",
    )
    use_kpi_optime = fields.Boolean(
        string="Track ROI Metrics",
        default=False,
        tracking=True,
        index=True,
        help="Enable ROI tracking for this task to measure time and cost savings",
    )
    kpi_date_end = fields.Date(
        string="Implementation Date",
        tracking=True,
        index=True,
        help="Date when the optimization was implemented and started producing results",
    )
    kpi_optime_frequency_type = fields.Selection(
        selection=[
            ("daily", "Daily"),
            ("weekly", "Weekly"),
            ("monthly", "Monthly"),
            ("quarterly", "Quarterly"),
            ("yearly", "Yearly"),
        ],
        string="Frequency Period",
        help="Period in which this operation occurs (daily, weekly, monthly, quarterly, or yearly)",
    )
    kpi_optime_frequency_interval = fields.Integer(
        string="Frequency Count",
        default=1,
        help="Number of times the operation occurs per selected period",
    )
    kpi_employee_ids = fields.Many2many(
        comodel_name="hr.employee",
        relation="project_task_hr_employee_rel",
        column1="project_task_id",
        column2="hr_employee_id",
        string="Affected Employees",
        help="Employees affected by this optimization, used to calculate ROI based on their real payroll costs",
    )
    kpi_saving_hours_daily = fields.Float(
        string="Daily Hours Saved",
        compute="_compute_time_savings",
        store=True,
        digits=(16, 2),
        help="Time saved per day (in hours) from this optimization",
    )
    kpi_saving_hours_weekly = fields.Float(
        string="Weekly Hours Saved",
        compute="_compute_time_savings",
        store=True,
        digits=(16, 2),
        help="Time saved per week (in hours) from this optimization",
    )
    kpi_saving_hours_monthly = fields.Float(
        string="Monthly Hours Saved",
        compute="_compute_time_savings",
        store=True,
        digits=(16, 2),
        help="Time saved per month (in hours) from this optimization",
    )

    # ------------------------------------------------------------
    # COMPUTE METHODS
    # ------------------------------------------------------------

    @api.depends(
        "kpi_optime_predev_min",
        "kpi_optime_postdev_min",
        "kpi_optime_frequency_type",
        "kpi_optime_frequency_interval",
        "kpi_employee_ids",
    )
    def _compute_time_savings(self):
        """Calculate time savings multiplied by affected employees."""
        for task in self:
            if not task.use_kpi_optime or not task.kpi_optime_predev_min:
                task.kpi_saving_hours_daily = 0
                task.kpi_saving_hours_weekly = 0
                task.kpi_saving_hours_monthly = 0
                continue

            time_saved_minutes = (
                task.kpi_optime_predev_min - task.kpi_optime_postdev_min
            )
            time_saved_hours = time_saved_minutes / MINUTES_PER_HOUR
            frequency_type = task.kpi_optime_frequency_type or "daily"
            frequency_count = task.kpi_optime_frequency_interval or 1
            num_employees = len(task.kpi_employee_ids) or 1

            if frequency_type == "weekly":
                task.kpi_saving_hours_weekly = time_saved_hours * frequency_count * num_employees
                task.kpi_saving_hours_monthly = task.kpi_saving_hours_weekly * WEEKS_PER_MONTH
                task.kpi_saving_hours_daily = task.kpi_saving_hours_weekly / WORKING_DAYS_PER_WEEK
            elif frequency_type == "daily":
                task.kpi_saving_hours_daily = time_saved_hours * frequency_count * num_employees
                task.kpi_saving_hours_weekly = task.kpi_saving_hours_daily * WORKING_DAYS_PER_WEEK
                task.kpi_saving_hours_monthly = task.kpi_saving_hours_daily * WORKING_DAYS_PER_MONTH
            elif frequency_type == "monthly":
                task.kpi_saving_hours_monthly = time_saved_hours * frequency_count * num_employees
                task.kpi_saving_hours_weekly = task.kpi_saving_hours_monthly / WEEKS_PER_MONTH
                task.kpi_saving_hours_daily = task.kpi_saving_hours_monthly / WORKING_DAYS_PER_MONTH
            elif frequency_type == "quarterly":
                quarterly_hours = time_saved_hours * frequency_count * num_employees
                task.kpi_saving_hours_monthly = quarterly_hours / MONTHS_PER_QUARTER
                task.kpi_saving_hours_weekly = task.kpi_saving_hours_monthly / WEEKS_PER_MONTH
                task.kpi_saving_hours_daily = task.kpi_saving_hours_monthly / WORKING_DAYS_PER_MONTH
            elif frequency_type == "yearly":
                yearly_hours = time_saved_hours * frequency_count * num_employees
                task.kpi_saving_hours_monthly = yearly_hours / MONTHS_PER_YEAR
                task.kpi_saving_hours_weekly = task.kpi_saving_hours_monthly / WEEKS_PER_MONTH
                task.kpi_saving_hours_daily = task.kpi_saving_hours_monthly / WORKING_DAYS_PER_MONTH
            else:
                task.kpi_saving_hours_daily = time_saved_hours * frequency_count * num_employees
                task.kpi_saving_hours_weekly = task.kpi_saving_hours_daily * WORKING_DAYS_PER_WEEK
                task.kpi_saving_hours_monthly = task.kpi_saving_hours_daily * WORKING_DAYS_PER_MONTH

    @api.depends("company_id")
    def _compute_company_currency(self):
        for task in self:
            task.company_currency = (
                task.company_id.currency_id or self.env.company.currency_id
            )

    # @api.depends('user_id')
    # def _compute_team_id(self):
    #    """ When changing the user, also set a team_id or restrict team id
    #    to the ones user_id is member of. """
    #    for task in self:
    #        if not task.user_id:
    #            continue
    #        user = task.user_id
    #        if task.team_id and user in (task.team_id.member_ids | task.team_id.user_id):
    #            continue
    #        team_domain = [('use_tasks', '=', True)] if task.type == 'task' else [('use_opportunities', '=', True)]
    #        team = self.env['crm.team']._get_default_team_id(user_id=user.id, domain=team_domain)
    #        if task.team_id != team:
    #            task.team_id = team.id

    # ------------------------------------------------------------
    # CONSTRAINTS
    # ------------------------------------------------------------

    @api.constrains("kpi_optime_predev_min", "kpi_optime_postdev_min")
    def _check_kpi_time_improvement(self):
        """Validate time improvement."""
        for task in self:
            if not task.use_kpi_optime:
                continue
            if (
                task.kpi_optime_predev_min
                and task.kpi_optime_postdev_min
                and task.kpi_optime_postdev_min >= task.kpi_optime_predev_min
            ):
                raise ValidationError(
                    "Time after development must be less than time before development. "
                    f"Current: {task.kpi_optime_postdev_min} min >= {task.kpi_optime_predev_min} min. "
                    "ROI tracking requires measurable time savings."
                )

    @api.constrains("kpi_optime_frequency_interval", "use_kpi_optime")
    def _check_kpi_frequency_interval(self):
        """Validate frequency interval is positive."""
        for task in self:
            if task.use_kpi_optime and task.kpi_optime_frequency_interval < 1:
                raise ValidationError(
                    "Frequency count must be at least 1. "
                    f"Current value: {task.kpi_optime_frequency_interval}"
                )

    @api.constrains(
        "use_kpi_optime",
        "state",
        "kpi_date_end",
        "kpi_employee_ids",
        "kpi_optime_predev_min",
        "kpi_optime_postdev_min",
        "kpi_optime_frequency_type",
    )
    def _check_kpi_required_fields(self):
        """Validate required ROI fields."""
        completed_roi_tasks = self.filtered(
            lambda t: t.use_kpi_optime and t.state in ["1_done", "done"]
        )

        for task in completed_roi_tasks:
            missing_fields = []

            if not task.kpi_date_end:
                missing_fields.append("Implementation Date")
            if not task.kpi_optime_predev_min:
                missing_fields.append("Time Before Development (minutes)")
            if not task.kpi_optime_postdev_min:
                missing_fields.append("Time After Development (minutes)")
            if not task.kpi_optime_frequency_type:
                missing_fields.append("Frequency Period")
            if not task.kpi_employee_ids:
                missing_fields.append("Affected Employees")

            if missing_fields:
                field_list = "\n  • ".join(missing_fields)
                raise ValidationError(
                    f"Cannot complete ROI tracking task '{task.name}' without the following required fields:\n\n"
                    f"  • {field_list}\n\n"
                    "Please complete all ROI metrics in the 'ROI Metrics' section."
                )

            employees_without_contract = task.kpi_employee_ids.filtered(
                lambda e: not e.contract_id or e.contract_id.state != "open"
            )
            if employees_without_contract:
                _logger.warning(
                    "Task '%s' (ID: %s) has employees without valid contracts: %s. "
                    "Financial calculations will return NULL for this task.",
                    task.name,
                    task.id,
                    ", ".join(employees_without_contract.mapped("name")),
                )

    # ------------------------------------------------------------
    # ACTION METHODS
    # ------------------------------------------------------------

    def action_view_sale_order(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "sale.order",
            "views": [[False, "form"]],
            "res_id": self.sale_order_id.id,
        }

    def action_create_sale_order(self):
        if any(task.sale_order_id for task in self):
            concerned_task = self.filtered("sale_order_id")
            ref_str = "\n".join(task.name for task in concerned_task)
            raise UserError(
                self.env._(
                    "You cannot create a quotation for a task that is already linked to a sale order.\nConcerned task(s):\n%(ref_str)s",
                    ref_str=ref_str,
                ),
            )
        if any(not task.partner_id for task in self):
            concerned_task = self.filtered(lambda task: not task.partner_id)
            ref_str = "\n".join(task.name for task in concerned_task)
            raise UserError(
                self.env._(
                    "You need to define a customer on the task before creating a related quotation.\nConcerned task(s):\n%(ref_str)s",
                    ref_str=ref_str,
                ),
            )
        # Validate season requirement
        if any(not task.season_id for task in self):
            concerned_task = self.filtered(lambda task: not task.season_id)
            ref_str = "\n".join(task.name for task in concerned_task)
            raise UserError(
                self.env._(
                    "You need to define an agricultural season on the task before creating a related quotation.\nConcerned task(s):\n%(ref_str)s",
                    ref_str=ref_str,
                ),
            )

        sale_orders = self.env["sale.order"]
        for task in self:
            sale_order_values = {
                "company_id": task.company_id.id or self.env.company.id,
                "partner_id": task.partner_id.id,
                "season_id": task.season_id.id,
                "origin": task.name,
            }
            sale_order = self.env["sale.order"].create(sale_order_values)

            # Link the task to the created sale order
            task.write({"sale_order_id": sale_order.id})

            # Add chatter message to the sale order
            sale_order.message_post_with_source(
                "mail.message_origin_link",
                render_values={"self": sale_order, "origin": task},
                subtype_xmlid="mail.mt_note",
            )

            sale_orders |= sale_order

        if len(sale_orders) == 1:
            return self.action_view_sale_order()

        return {
            "type": "ir.actions.act_window",
            "name": _("Created Quotations"),
            "res_model": "sale.order",
            "view_mode": "list,form",
            "domain": [("id", "in", sale_orders.ids)],
        }
