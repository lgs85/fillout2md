import json
import re

# -----------------
# Helper functions
# -----------------

FIELD_TYPE_NAMES = {
    'ShortAnswer': 'Short Answer',
    'LongAnswer': 'Long Answer',
    'EmailInput': 'Email',
    'PhoneNumber': 'Phone Number',
    'NumberInput': 'Number',
    'URLInput': 'URL',
    'DatePicker': 'Date',
    'TimePicker': 'Time',
    'DateTimePicker': 'Date & Time',
    'Dropdown': 'Dropdown',
    'MultipleChoice': 'Multiple Choice',
    'Checkbox': 'Checkbox',
    'FileUpload': 'File Upload',
    'Signature': 'Signature',
    'Rating': 'Rating',
    'Slider': 'Slider',
    'Matrix': 'Matrix',
    'Address': 'Address',
    'Payment': 'Payment',
    'Calculation': 'Calculation',
}

def format_field_type(field_type):
    """Convert camelCase field types to readable names"""
    return FIELD_TYPE_NAMES.get(field_type, field_type)

def clean_html(s):
    if not s:
        return ""
    return re.sub(r"<.*?>", "", s).strip()

def extract_widget_id(var_string):
    m = re.search(r"\['([A-Za-z0-9]+)'\]", var_string)
    return m.group(1) if m else var_string

# Build option map and widget labels
def build_option_map_and_labels(widgets):
    option_map = {}
    widget_labels = {}
    dropdown_options = {}

    def process_widget(wid, widget):
        label = clean_html(widget.get("template", {}).get("label", {}).get("logic", {}).get("value"))
        wtype = widget.get("type")
        if label:
            widget_labels[wid] = {'label': label, 'type': wtype}

        if wtype in ["Dropdown", "MultipleChoice", "Checkbox"]:
            opts = []
            for opt in widget.get("template", {}).get("options", {}).get("staticOptions", []):
                opt_id = opt.get("id")
                opt_label = clean_html(opt.get("label", {}).get("logic", {}).get("value"))
                option_map[opt_id] = {"field_label": label, "option_label": opt_label, "type": wtype}
                opts.append(opt_label)
            if label:  # Only add if label exists
                dropdown_options[wid] = {'label': label, 'options': opts}

        # Process nested widgets
        children = widget.get('template', {}).get('widgets', {})
        for cid, cwidget in children.items():
            process_widget(cid, cwidget)

    for wid, widget in widgets.items():
        process_widget(wid, widget)

    return option_map, widget_labels, dropdown_options

# Determine if a widget is multi-select
def is_multi_select(wtype):
    return wtype == 'Checkbox'

# Parse Fillout logic into human-readable text
def parse_logic(logic, option_map, widget_labels):
    if not logic or not isinstance(logic, dict):
        return None

    if 'and' in logic and not logic['and']:
        return None
    if 'or' in logic and not logic['or']:
        return None

    # Handle === operator
    if '===' in logic:
        left, right = logic['===']

        if isinstance(left, dict) and 'var' in left:
            widget_id = extract_widget_id(left['var'])
            left_info = widget_labels.get(widget_id, {'label': left['var'], 'type': None})
            left_label = left_info['label']
            left_type = left_info['type']
        else:
            left_label = str(left)
            left_type = None

        if isinstance(right, dict) and 'pickerStringTemplate' in right:
            right_id = right['pickerStringTemplate'].get('value')
            right_info = option_map.get(right_id, {'option_label': right_id, 'type': left_type})
            right_label = right_info['option_label']
        else:
            right_label = str(right)

        if is_multi_select(left_type):
            return f"{left_label} contains '{right_label}'"
        else:
            return f"{left_label} == '{right_label}'"

    # Handle >= operator
    if '>=' in logic:
        left, right = logic['>=']
        left_str = parse_var_or_value(left, widget_labels)
        right_str = parse_var_or_value(right, widget_labels)
        return f"{left_str} >= {right_str}"

    # Handle <= operator
    if '<=' in logic:
        left, right = logic['<=']
        left_str = parse_var_or_value(left, widget_labels)
        right_str = parse_var_or_value(right, widget_labels)
        return f"{left_str} <= {right_str}"

    # Handle AND operator
    if 'and' in logic:
        parts = [parse_logic(item, option_map, widget_labels) for item in logic['and']]
        parts = [p for p in parts if p]
        return ' AND '.join(parts) if parts else None

    # Handle OR operator
    if 'or' in logic:
        parts = [parse_logic(item, option_map, widget_labels) for item in logic['or']]
        parts = [p for p in parts if p]
        return ' OR '.join(parts) if parts else None

    return None

def parse_var_or_value(obj, widget_labels):
    """Helper to parse either a variable reference or a direct value"""
    if isinstance(obj, dict):
        if 'var' in obj:
            widget_id = extract_widget_id(obj['var'])
            widget_info = widget_labels.get(widget_id, {'label': obj['var']})
            return widget_info['label']
        elif 'pickerStringTemplate' in obj:
            return obj['pickerStringTemplate'].get('value', '')
    return str(obj)

# Extract human-readable condition
def extract_condition(widget, option_map, widget_labels):
    # Check showOrHideCondition first
    show_hide_logic = widget.get('template', {}).get('showOrHideCondition', {}).get('logic')
    show_hide_cond = parse_logic(show_hide_logic, option_map, widget_labels)
    
    # Check validation condition
    validation_logic = widget.get('template', {}).get('condition', {}).get('logic')
    validation_cond = parse_logic(validation_logic, option_map, widget_labels)
    
    # Combine both if present
    conditions = []
    if show_hide_cond:
        conditions.append(f"Show when: {show_hide_cond}")
    if validation_cond:
        conditions.append(f"Validate: {validation_cond}")
    
    return ' | '.join(conditions) if conditions else None

# Walk widgets in order by position
def walk_widgets_in_order(widgets, option_map, widget_labels, dropdown_options):
    sorted_widgets = sorted(
        widgets.values(),
        key=lambda w: (w.get('position', {}).get('row', 0), w.get('position', {}).get('column', 0))
    )
    questions = []
    for widget in sorted_widgets:
        wid = widget.get('id')
        t = widget.get('type')
        if t not in ['Text', 'Button', 'ThankYou', 'Divider', 'Paragraph']:
            template = widget.get('template', {})
            label = clean_html(template.get('label', {}).get('logic', {}).get('value'))
            caption = clean_html(template.get('caption', {}).get('logic', {}).get('value'))
            sublabel = clean_html(template.get('sublabel', {}).get('logic', {}).get('value'))
            condition = extract_condition(widget, option_map, widget_labels)
            required = template.get('required', {}).get('logic')

            if label:
                entry = {
                    'label': label,
                    'caption': caption or sublabel,
                    'type': t,
                    'required': required
                }
                
                # Add options if it's a dropdown/multiple choice
                if wid in dropdown_options:
                    entry['options'] = dropdown_options[wid]['options']
                
                if condition:
                    entry['condition'] = condition
                    
                questions.append(entry)

        children = widget.get('template', {}).get('widgets', {})
        if children:
            questions.extend(walk_widgets_in_order(children, option_map, widget_labels, dropdown_options))
    return questions

# -----------------
# Main script
# -----------------
with open('fillout.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

steps = data.get('template', {}).get('steps', {})
all_widgets = {}
for step_id, step in steps.items():
    all_widgets.update(step.get('template', {}).get('widgets', {}))

option_map, widget_labels, dropdown_options = build_option_map_and_labels(all_widgets)

questions = []
for step_id, step in steps.items():
    step_name = step.get('name', step_id)
    step_type = step.get('type')
    
    # Skip login and ending steps
    if step_type in ['login', 'ending', 'submission_review']:
        continue
        
    step_widgets = step.get('template', {}).get('widgets', {})
    step_questions = walk_widgets_in_order(step_widgets, option_map, widget_labels, dropdown_options)
    
    if step_questions:
        questions.append({
            'step_name': step_name,
            'questions': step_questions
        })

# Generate Markdown
md_lines = ['# Form Questions\n']
for step_data in questions:
    md_lines.append(f"# {step_data['step_name']}\n")
    
    for q in step_data['questions']:
        req_marker = " **(Required)**" if q.get('required') else ""
        md_lines.append(f"## {q['label']}{req_marker}")
        md_lines.append(f"**Type:** {format_field_type(q['type'])}\n")
        
        if q.get('caption'):
            md_lines.append(f"**Caption:** {q['caption']}\n")
        
        if q.get('options'):
            md_lines.append(f"**Options:**")
            for opt in q['options']:
                md_lines.append(f"- {opt}")
            md_lines.append('')
        
        if q.get('condition'):
            md_lines.append(f"**Condition:** {q['condition']}\n")
        
        md_lines.append('---\n')

with open('form_questions.md', 'w', encoding='utf-8') as f:
    f.write('\n'.join(md_lines))

print("Markdown file 'form_questions.md' generated successfully.")