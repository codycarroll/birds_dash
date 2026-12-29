import os

import pandas as pd
import numpy as np
import plotly.graph_objs as go
from dash import Dash, dcc, html, ctx
from dash.dependencies import Input, Output, State, MATCH
from datetime import datetime, timedelta
from scipy.interpolate import interp1d
from figures import *

# -------------------------------- DATA PREP -------------------------------- #

def make_long(df):
    # Pivoting the DataFrame from wide to long format
    dflong = df.melt(id_vars=['AVIBASEID', 'yr_db'],
                     var_name='week',
                     value_name='count')
    # Removing the 'Week-' prefix and converting the 'week' column to numeric
    dflong['week'] = dflong['week'].str.replace('Week-', '').astype(int)
    return dflong


def load_long(directory, suffix):
    """Read every database-year file in a directory into one long DataFrame.

    Files are discovered rather than listed, so adding a year to the dashboard
    is a matter of rerunning prepare_data.py -- no code change here. A year is
    only offered in the UI if a file for it actually loaded.
    """
    frames = []
    for db in DATABASES:
        for year in YEARS:
            path = os.path.join(directory, f'{yr_db_key(db, year)}{suffix}')
            if os.path.exists(path):
                frames.append(make_long(pd.read_csv(path)))
    if not frames:
        raise FileNotFoundError(f'no *{suffix} files found in {directory}/ -- run prepare_data.py')
    return pd.concat(frames, ignore_index=True)


# Bird id's:
birdids_df = pd.read_csv("data/birdids.csv")
birdids = birdids_df['x'].tolist()

#skip these bird ids:
skipid = ["0B1B2EB6", "77567086", "930E8874", "115F04DD", "B12B8816", "9BEECB7E"] #["Fox Sparrow", "Selasphorus sp.", "Ridgway's Rail (obsoletus)","green-winged teal", "western flycatcher", "american coot"]

# Bird dictionary:
bird_dict = pd.read_pickle("data/name_aviD_dict_22.pickle")

# Raw (relative frequency) and functionally smoothed data, all database-years:
allbirdsrel_long = load_long("data/raw", "rel_raw.csv")
allbirdsrel_smoothed_long = load_long("data/smoothed", "rel_fsmoothed.csv")

# Database-years that actually have data, used to build the filter controls
available_yr_dbs = set(allbirdsrel_long['yr_db']) | set(allbirdsrel_smoothed_long['yr_db'])
available_years = [yr for yr in YEARS
                   if any(yr_db_key(db, yr) in available_yr_dbs for db in DATABASES)]
available_databases = [db for db in DATABASES
                       if any(yr_db_key(db, yr) in available_yr_dbs for yr in YEARS)]


def selected_yr_dbs(databases, years):
    """Cross the database and year pickers into the yr_db keys stored in the data."""
    return [yr_db_key(db, yr)
            for db in (databases or [])
            for yr in (years or [])
            if yr_db_key(db, yr) in available_yr_dbs]


# ----------------------------------- APP ----------------------------------- #
app = Dash(__name__)
server = app.server
app.title = "Bird Dash"  # Tab Name


def bird_options():
    """Dropdown options for every bird that has data and isn't on the skip list."""
    bird_dict_data = {}
    birds_with_data = set(allbirdsrel_long['AVIBASEID']) | set(allbirdsrel_smoothed_long['AVIBASEID'])
    for b_id in bird_dict.keys():
        if b_id in skipid:
            pass
        elif b_id in birds_with_data:
            bird_dict_data[b_id] = bird_dict[b_id]
    return sorted(bird_dict_data.items(), key=lambda item: item[1])


SORTED_BIRD_IDS = bird_options()

# Default filter state: both databases, the two most recent years. All 16
# database-years at once is legible but busy, so the dashboard opens on the
# recent comparison and the "All years" shortcut expands it in one click.
DEFAULT_YEAR_COUNT = 2
DEFAULT_DATABASES = list(available_databases)
DEFAULT_YEARS = available_years[-DEFAULT_YEAR_COUNT:]

LABEL_STYLE = {'fontWeight': 'bold', 'marginRight': '8px'}
ROW_STYLE = {'display': 'flex', 'alignItems': 'center', 'flexWrap': 'wrap',
             'gap': '6px', 'margin': '6px 0'}
SHORTCUT_STYLE = {'fontSize': '12px', 'padding': '2px 8px', 'cursor': 'pointer',
                  'border': '1px solid #2a5f6d', 'borderRadius': '3px',
                  'backgroundColor': 'white', 'color': '#2a5f6d'}


def create_database_year_controls(panel):
    """Database and year filters for one panel of the dashboard.

    The two are separate pickers crossed together rather than one checklist of
    every combination -- with 8 years and 2 databases that would be 16 boxes.
    Pattern-matching ids ({'type': ..., 'panel': ...}) let both panels share the
    year-shortcut callback below.
    """
    return html.Div([
        html.Div([
            html.Span('Database:', style=LABEL_STYLE),
            dcc.Checklist(
                id={'type': 'database-checklist', 'panel': panel},
                options=[{'label': DATABASES[db], 'value': db} for db in available_databases],
                value=DEFAULT_DATABASES,
                inline=True,
                inputStyle={'marginRight': '4px', 'marginLeft': '10px'}
            )
        ], style=ROW_STYLE),
        html.Div([
            html.Span('Years:', style=LABEL_STYLE),
            dcc.Checklist(
                id={'type': 'year-checklist', 'panel': panel},
                options=[{'label': str(yr), 'value': yr} for yr in available_years],
                value=DEFAULT_YEARS,
                inline=True,
                inputStyle={'marginRight': '4px', 'marginLeft': '10px'}
            ),
            html.Button('All years', id={'type': 'year-all', 'panel': panel},
                        n_clicks=0, style=SHORTCUT_STYLE),
            html.Button('Clear', id={'type': 'year-none', 'panel': panel},
                        n_clicks=0, style=SHORTCUT_STYLE),
        ], style=ROW_STYLE)
    ])


SEASON_SWATCHES = [
    ('Winter', 'rgba(179, 131, 255, 0.16)'),
    ('Spring', 'rgba(0, 186, 56, 0.16)'),
    ('Summer', 'rgba(163, 165, 0, 0.16)'),
    ('Fall', 'rgba(229, 135, 0, 0.16)'),
]


def create_shared_legend(yr_dbs):
    """One legend for the whole comparison row, drawn in HTML rather than Plotly.

    Every comparison plot shows the same database-years, so a per-figure legend
    would repeat the same 20 entries on each chart and -- at half the page width
    -- take more room than the chart itself. Drawn once here, the plots keep
    their full height.
    """
    def swatch(color, dashed=False, season=False):
        style = {'display': 'inline-block', 'width': '26px', 'flex': '0 0 26px',
                 'marginRight': '6px', 'verticalAlign': 'middle'}
        if season:
            return html.Span(style={**style, 'height': '12px', 'backgroundColor': color})
        if dashed:
            # dashes as a repeating gradient, mirroring the plot's dashed lines
            return html.Span(style={**style, 'height': '4px', 'backgroundImage':
                                    f'repeating-linear-gradient(to right, {color} 0 7px, transparent 7px 12px)'})
        return html.Span(style={**style, 'height': '4px', 'backgroundColor': color})

    def entry(label, mark):
        return html.Span([mark, html.Span(label, style={'fontSize': '12px'})],
                         style={'display': 'inline-flex', 'alignItems': 'center',
                                'marginRight': '16px', 'marginBottom': '4px'})

    def section(title, entries, extra_style=None):
        return html.Div([
            html.Div(title, style={'fontWeight': 'bold', 'fontSize': '12px', 'marginBottom': '4px'}),
            html.Div(entries, style={'display': 'flex', 'flexWrap': 'wrap'})
        ], style={**(extra_style or {})})

    seasons = [entry(name, swatch(color, season=True)) for name, color in SEASON_SWATCHES]
    series = [entry(db_year_fullname[d],
                    swatch(db_year_color_dict[d], dashed=db_year_dash_dict[d] != 'solid'))
              for d in sort_db_years(yr_dbs)]

    # The season bands are fixed background context, the database-years are the
    # data -- kept in separate titled blocks so they don't read as one list.
    return html.Div([
        section('Season', seasons),
        section('Database / Year', series,
                {'marginTop': '8px', 'paddingTop': '8px', 'borderTop': '1px solid #e0e0e0'})
    ], style={'backgroundColor': 'white', 'border': '1px solid lightgrey',
              'padding': '8px 10px', 'margin': '10px 0', 'textAlign': 'left'})


def create_bird_controls():
    """
    Creates a set of controls for selecting and configuring visualizations
    in side-by-side plot.

    Returns:
        html.Div: A Div containing the following controls:
            - Dropdown for selecting a bird from a sorted list of bird IDs and names.
            - RadioItems for selecting the type of data to display (smooth or raw).
            - RadioItems for selecting the scale type (fixed or relative).
            - Checklists for selecting which databases and years to include.
    """
    return html.Div([
        dcc.Dropdown(
            id='bird-dropdown',
            options=[{'label': bird_name, 'value': bird_id} for bird_id, bird_name in SORTED_BIRD_IDS],
            value=SORTED_BIRD_IDS[0][0] if SORTED_BIRD_IDS else None
        ),
        dcc.RadioItems(
            id='data-type-radio',
            options=[
                {'label': 'Smooth Data', 'value': 'smooth'},
                {'label': 'Raw Data', 'value': 'raw'}
            ],
            value='smooth',
            inline=True
        ),
        dcc.RadioItems(
            id='scale-type-radio',
            options=[
                {'label': 'Fix Scale', 'value': 'fixed'},
                {'label': 'Relative Scale', 'value': 'relative'}
            ],
            value='relative',
            inline=True
        ),
        create_database_year_controls('single')
    ])


def create_comparison_controls():
    """
    Creates a set of controls for selecting and configuring visualizations
    in multiple comparison plot.

    Returns:
        html.Div: A Div containing the following controls:
            - Dropdown for selecting multiple birds from a sorted list of bird IDs and names.
            - RadioItems for selecting the plot type (rectangular or circular).
            - RadioItems for selecting the type of data to display (smooth or raw).
            - RadioItems for selecting the scale type (fixed or relative).
            - Checklists for selecting which databases and years to include.
            - Div for displaying the comparison plots.
    """
    return html.Div([
        dcc.Dropdown(
            id='multi-bird-dropdown',
            options=[{'label': bird_name, 'value': bird_id} for bird_id, bird_name in SORTED_BIRD_IDS],
            value=[],
            multi=True
        ),
        dcc.RadioItems(
            id='plot-type-radio',
            options=[
                {'label': 'Rectangular Plot', 'value': 'rectangular'},
                {'label': 'Circular Plot', 'value': 'circular'}
            ],
            value='rectangular',
            inline=True
        ),
        dcc.RadioItems(
            id='data-type-radio-multi',
            options=[
                {'label': 'Smooth Data', 'value': 'smooth'},
                {'label': 'Raw Data', 'value': 'raw'}
            ],
            value='smooth',
            inline=True
        ),
        dcc.RadioItems(
            id='scale-type-radio-multi',
            options=[
                {'label': 'Fix Scale', 'value': 'fixed'},
                {'label': 'Relative Scale', 'value': 'relative'}
            ],
            value='relative',
            inline=True
        ),
        create_database_year_controls('multi'),
        html.Div(id='comparison-plot-container')
    ])


# App layout
app.layout = html.Div([
    # Title
    html.Div(children='NorCal Bird Dashboard',
             style={'fontSize': 50, 'fontWeight': 'bold'}),
     
    html.Br(),  # Line Break

    # About section
    html.Div(children=f'''
        Welcome to the NorCal Bird Dashboard, an interactive tool for visualizing bird population trends in Northern CA and Nevada.
        This dashboard allows you to explore data for {len(SORTED_BIRD_IDS)} bird species across {len(available_years)} years
        ({available_years[0]}-{available_years[-1]}) of eBird and iNaturalist observations. Enhance your analysis by:
    '''),
    html.Ul([
        html.Li([
            html.B('Data Type: '),
            'Choose between raw data for precise readings or smoothed data for trend analysis.'
        ], style={'marginBottom': '5px'}),
        html.Li([
            html.B('Scale Options: '),
            'Opt for a fixed scale to compare all birds uniformly or a relative scale to focus on individual species.'
        ], style={'marginBottom': '5px'}),
        html.Li([
            html.B('Filtering: '),
            'Refine your view by selecting specific databases and years to suit your needs. '
            'Not every species was recorded in every database-year, so a curve may be absent for some selections.'
        ], style={'marginBottom': '5px'}),
        html.Li([
            html.B('Reading the lines: '),
            'Each year has its own color, the same color in both databases. '
            'eBird is drawn with solid lines and iNaturalist with dashed lines.'
        ], style={'marginBottom': '5px'}),
        html.Li([
            html.B('eBird data: '),
            'An eBird curve is based on the share of all checklists in a week that report the species, so it accounts for how many '
            'people were out birding. Source: ',
            html.A('eBird Observation Dataset on GBIF', href='https://doi.org/10.15468/aomfnb'), ' (CC BY 4.0).'
        ], style={'marginBottom': '5px'}),
        html.Li([
            html.B('Theoretical Baseline: '),
            'The dashed gray line on the graphs represents the relative frequency of a theoretical bird whose prevalence is uniform over the entire year.'
        ], style={'marginBottom': '5px'})
    ]),

    html.Br(),  # Line Break
    html.Div(children='''
    To cite this app, use the following citation:
     C. Carroll., S. Waterman, and A. Zhang. "NorCal Bird Dashboard." 2025. https://birds-dash-547zxcr6ea-uc.a.run.app/
    '''),

    html.Br(),  # Line Break
    html.Br(),

    html.Div([
        html.H2('Bird Seasonality Pattern', style={'textAlign': 'left', 'fontWeight': 'bold'}),
        create_bird_controls(),
        html.Div(id='plot-container')
    ], style={'backgroundColor': '#f1f8f9', 'padding': '10px', 'border': '2px solid #2a5f6d'}),

    html.Br(),  # Line Break
    html.Br(),

    html.Div([
        html.H2('Compare Multiple Birds', style={'textAlign': 'left', 'fontWeight': 'bold'}),
        create_comparison_controls()
    ], style={'backgroundColor': '#f1f8f9', 'padding': '10px', 'border': '2px solid #2a5f6d'})
])

@app.callback(
    Output({'type': 'year-checklist', 'panel': MATCH}, 'value'),
    Input({'type': 'year-all', 'panel': MATCH}, 'n_clicks'),
    Input({'type': 'year-none', 'panel': MATCH}, 'n_clicks'),
    prevent_initial_call=True
)
def set_years(all_clicks, none_clicks):
    """Select-all / clear shortcuts for the year checklist (both panels)."""
    return list(available_years) if ctx.triggered_id['type'] == 'year-all' else []


@app.callback(
    Output('plot-container', 'children'),
    Input('bird-dropdown', 'value'),
    Input('data-type-radio', 'value'),
    Input('scale-type-radio', 'value'),
    Input({'type': 'database-checklist', 'panel': 'single'}, 'value'),
    Input({'type': 'year-checklist', 'panel': 'single'}, 'value')
)
def update_bird_plot(bird_id, data_type, scale_type, selected_databases, selected_years):
    """
    Updates the side-by-side bird plot based on user selections.
    """
    yr_dbs = selected_yr_dbs(selected_databases, selected_years)
    if not bird_id or not yr_dbs:
        return html.Div('Select at least one database and one year.',
                        style={'padding': '20px', 'fontStyle': 'italic'})

    birds_df = allbirdsrel_smoothed_long if data_type == 'smooth' else allbirdsrel_long
    birds_df = birds_df[birds_df['yr_db'].isin(yr_dbs)]
    if birds_df[birds_df['AVIBASEID'] == bird_id].empty:
        return html.Div('No data for this bird in the selected databases and years.',
                        style={'padding': '20px', 'fontStyle': 'italic'})

    fig_rect_polar = create_sidebysideplot(bird_dict, birds_df, bird_id, scale_type)
    return html.Div([
        html.Div(dcc.Graph(figure=fig_rect_polar, 
                           config={"toImageButtonOptions": {"width": 1500, "height": 500, "scale": 2, "filename": 'bird_szn_figure'}}))
    ], style={'textAlign': 'center', 'backgroundColor': 'white', 'padding': '10px', 'border': '1px solid lightgrey'})

@app.callback(
    Output('comparison-plot-container', 'children'),
    Input('multi-bird-dropdown', 'value'),
    Input('plot-type-radio', 'value'),
    Input('data-type-radio-multi', 'value'),
    Input('scale-type-radio-multi', 'value'),
    Input({'type': 'database-checklist', 'panel': 'multi'}, 'value'),
    Input({'type': 'year-checklist', 'panel': 'multi'}, 'value')
)
def update_comparison_plot(bird_ids, plot_type, data_type, scale_type, selected_databases, selected_years):
    """
    Updates the comparison bird plot based on user selections.
    """
    if not bird_ids:
        return html.Div("No birds selected")

    yr_dbs = selected_yr_dbs(selected_databases, selected_years)
    if not yr_dbs:
        return html.Div('Select at least one database and one year.',
                        style={'padding': '20px', 'fontStyle': 'italic'})

    birds_df = allbirdsrel_smoothed_long if data_type == 'smooth' else allbirdsrel_long
    birds_df = birds_df[birds_df['yr_db'].isin(yr_dbs) & birds_df['AVIBASEID'].isin(bird_ids) & ~birds_df['AVIBASEID'].isin(skipid)]
    if birds_df.empty:
        return html.Div('No data for these birds in the selected databases and years.',
                        style={'padding': '20px', 'fontStyle': 'italic'})

    # Calculate the maximum y-value for relative scaling
    max_y_value = birds_df['count'].max() * 1.1 if scale_type == 'relative' else None

    plots = []
    for bird_id in bird_ids:
        if birds_df[birds_df['AVIBASEID'] == bird_id].empty:
            continue
        # Legend suppressed per figure -- create_shared_legend draws it once below
        if plot_type == 'rectangular':
            fig = rectangular_plot(bird_dict, birds_df, [bird_id], scale_type, max_y_value,
                                   show_legend_box=False)
        else:
            fig = circular_plot(bird_dict, birds_df, [bird_id], scale_type, max_y_value,
                                show_legend_box=False)

        plots.append(dcc.Graph(figure=fig,
                               config={"toImageButtonOptions": {"width": 750, "height": 600, "scale": 3, "filename": 'bird_szn_figure2'}},
                               # minWidth lets the pair stack instead of squeezing on narrow screens
                               style={'display': 'inline-block', 'width': '45%', 'minWidth': '420px',
                                      'margin': '10px', 'border': '1px solid lightgrey'}))

    return html.Div([
        create_shared_legend([d for d in yr_dbs if d in set(birds_df['yr_db'])]),
        html.Div(plots, style={'textAlign': 'center'})
    ])


if __name__ == '__main__':
    # app.run works on both Dash 2.x and 3.x; run_server was removed in Dash 3.
    app.run(debug=True)
