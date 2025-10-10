# Test file with intentional formatting errors for pipeline validation - TESTING

import  os
from   datetime import datetime
import json,sys
from odoo import models,fields , api
from odoo.exceptions import UserError,ValidationError


class TestValidationErrors(models.Model):   
    _name='test.validation.errors'
    _description="Test model with formatting errors"
    
    # Bad spacing and quotes
    name=fields.Char( string='Name' ,required=True)
    amount = fields.Float(string="Amount"  )
    date_field=fields.Date(   string='Date Field')
    
    # Mixed quotes and bad formatting
    def test_method(self,param1,param2):
        """Method with formatting issues"""
        if param1=='test':
            result=param1+param2
            return result
        else:   
            return False
            
    def another_method( self ):
        # Line too long and bad spacing
        very_long_variable_name_that_exceeds_line_limit = "This is a very long string that definitely exceeds the 80 character limit and should trigger flake8 errors"
        
        # Trailing whitespace on next line
        test_var = "with trailing spaces"    
        
        # Multiple blank lines


        
        return test_var
        
    # No docstring and bad method name
    def badMethodName(self):
        pass
        
    @api.depends('name','amount')  
    def _compute_something(self):
        for rec in self:
            if rec.name:
                rec.computed_field=rec.name.upper()