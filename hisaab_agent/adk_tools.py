"""Build the same ADK and Gemini Live declarations for shared business functions."""

def function_tool(fn):
    from google.adk.tools import FunctionTool

    if fn.__name__ != 'prepare_sale_by_name':
        return FunctionTool(func=fn)

    class SaleTool(FunctionTool):
        def _get_declaration(self):
            from google.genai import types

            declaration = super()._get_declaration()
            # A Python dict annotation alone does not describe the required line fields.
            declaration.parameters = types.Schema(
                type='OBJECT', required=['items'], properties={
                    'items': types.Schema(type='ARRAY', items=types.Schema(
                        type='OBJECT', required=['name', 'quantity', 'unit'], properties={
                            'name': types.Schema(type='STRING'),
                            'quantity': types.Schema(type='STRING'),
                            'unit': types.Schema(type='STRING', enum=['g', 'kg', 'ml', 'l', 'unit']),
                        },
                    )),
                    'customer_name': types.Schema(type='STRING'),
                    'cash_rupees': types.Schema(type='STRING', nullable=True),
                },
            )
            declaration.parameters_json_schema = None
            return declaration

    return SaleTool(func=fn)
