# Archivo de prueba con errores específicos para validación

import os,sys
import json
from datetime import datetime
from odoo import models, fields, api


class TestSpecificErrors(models.Model):
    _name = 'test.specific.errors'
    _description = 'Test model for specific validation errors'

    # Error de spacing en asignaciones
    name=fields.Char(string="Name")
    amount=fields.Float()

    def method_with_errors(self):
        # Línea demasiado larga que excede 79 caracteres y debería generar E501
        result = "Esta es una línea muy larga que definitivamente excede el límite de 79 caracteres establecido por PEP8 y debería generar un error E501 de flake8"
        
        # Espacios al final de línea        
        variable_with_trailing_spaces = "test"    
        
        # Múltiples líneas vacías consecutivas


        
        # Comparación con == None en lugar de is None (E711)
        if variable_with_trailing_spaces == None:
            pass
            
        # Import no usado (F401 será detectado)
        import unused_module
        
        return result