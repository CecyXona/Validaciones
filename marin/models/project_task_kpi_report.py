"""ROI Analysis Report with real payroll cost calculations."""

from odoo import fields, models, tools


WEEKS_PER_MONTH = 4
MONTHS_PER_YEAR = 12


class ProjectTaskKpiReport(models.Model):
    """ROI report with real payroll costs from hr.contract.

    SQL View accessible only to project managers.
    """

    _name = "project.task.kpi.report"
    _description = "ROI Analysis Report"
    _auto = False
    _rec_name = "task_id"
    _order = "implementation_date desc, monthly_savings desc"

    # ------------------------------------------------------------
    # FIELDS
    # ------------------------------------------------------------

    task_id = fields.Many2one(
        comodel_name="project.task",
        string="Task",
        readonly=True,
    )
    project_id = fields.Many2one(
        comodel_name="project.project",
        string="Project",
        readonly=True,
    )
    creation_date = fields.Date(
        string="Creation Date",
        readonly=True,
    )
    implementation_date = fields.Date(
        string="Implementation Date",
        readonly=True,
    )

    time_before_minutes = fields.Float(
        string="Time Before (min)",
        readonly=True,
        digits=(16, 2),
    )
    time_after_minutes = fields.Float(
        string="Time After (min)",
        readonly=True,
        digits=(16, 2),
    )
    hours_saved_daily = fields.Float(
        string="Daily Hours Saved",
        readonly=True,
        digits=(16, 2),
    )
    hours_saved_weekly = fields.Float(
        string="Weekly Hours Saved",
        readonly=True,
        digits=(16, 2),
    )
    hours_saved_monthly = fields.Float(
        string="Monthly Hours Saved",
        readonly=True,
        digits=(16, 2),
    )

    avg_cost_per_hour = fields.Monetary(
        string="Avg. Hourly Cost",
        readonly=True,
        currency_field="company_currency",
        help="Average hourly cost of affected employees based on their wage",
    )
    daily_savings = fields.Monetary(
        string="Daily Savings",
        readonly=True,
        currency_field="company_currency",
    )
    weekly_savings = fields.Monetary(
        string="Weekly Savings",
        readonly=True,
        currency_field="company_currency",
    )
    monthly_savings = fields.Monetary(
        string="Monthly Savings",
        readonly=True,
        currency_field="company_currency",
    )
    roi_value = fields.Monetary(
        string="12-Month ROI",
        readonly=True,
        currency_field="company_currency",
        help="Projected savings over 12 months",
    )

    company_currency = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        readonly=True,
    )

    # ------------------------------------------------------------
    # SQL VIEW DEFINITION
    # ------------------------------------------------------------

    def init(self):
        """Initialize SQL view with hourly costs from payroll."""
        tools.drop_view_if_exists(self.env.cr, self._table)
        query = """
            CREATE OR REPLACE VIEW {table} AS (
                WITH employee_hourly_costs AS (
                    SELECT
                        rel.project_task_id,
                        SUM(
                            contract.wage / (COALESCE(calendar.hours_per_week, 45) * %(weeks_per_month)s)
                        ) AS avg_hourly_cost
                    FROM
                        project_task_hr_employee_rel AS rel
                        INNER JOIN hr_contract AS contract
                            ON rel.hr_employee_id = contract.employee_id
                        INNER JOIN project_task AS task
                            ON rel.project_task_id = task.id
                        LEFT JOIN resource_calendar AS calendar
                            ON contract.resource_calendar_id = calendar.id
                    WHERE
                        contract.state = 'open'
                        AND contract.wage > 0
                        AND task.kpi_date_end >= contract.date_start
                        AND (contract.date_end IS NULL
                             OR task.kpi_date_end <= contract.date_end)
                    GROUP BY rel.project_task_id
                )
                SELECT
                    task.id AS id,
                    task.id AS task_id,
                    task.project_id,
                    task.create_date::date AS creation_date,
                    task.kpi_date_end AS implementation_date,
                    task.kpi_optime_predev_min AS time_before_minutes,
                    task.kpi_optime_postdev_min AS time_after_minutes,
                    task.kpi_saving_hours_daily AS hours_saved_daily,
                    task.kpi_saving_hours_weekly AS hours_saved_weekly,
                    task.kpi_saving_hours_monthly AS hours_saved_monthly,
                    costs.avg_hourly_cost AS avg_cost_per_hour,
                    COALESCE(task.kpi_saving_hours_daily * costs.avg_hourly_cost, 0) AS daily_savings,
                    COALESCE(task.kpi_saving_hours_weekly * costs.avg_hourly_cost, 0) AS weekly_savings,
                    COALESCE(task.kpi_saving_hours_monthly * costs.avg_hourly_cost, 0) AS monthly_savings,
                    COALESCE(task.kpi_saving_hours_monthly * costs.avg_hourly_cost * %(months_per_year)s, 0) AS roi_value,
                    COALESCE(company.currency_id,
                             (SELECT currency_id FROM res_company ORDER BY id LIMIT 1)) AS company_currency
                FROM
                    project_task AS task
                    LEFT JOIN employee_hourly_costs AS costs
                        ON task.id = costs.project_task_id
                    LEFT JOIN res_company AS company
                        ON task.company_id = company.id
                WHERE
                    task.use_kpi_optime = TRUE
                    AND task.state IN ('1_done', 'done')
                    AND task.parent_id IS NULL
            )
        """.format(
            table=self._table
        )
        self.env.cr.execute(
            query,
            {
                "weeks_per_month": WEEKS_PER_MONTH,
                "months_per_year": MONTHS_PER_YEAR,
            },
        )
