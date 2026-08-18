import plotly.graph_objs as go
import numpy as np
import pandas as pd
from scipy.interpolate import interp1d
from plotly.subplots import make_subplots
from datetime import datetime, timedelta


# Years and databases the dashboard carries
YEARS = list(range(2017, 2025))
DATABASES = {'ebird': 'eBird', 'inat': 'iNat'}


def yr_db_key(database, year):
    """'ebird', 2017 -> 'ebird17' (the yr_db value stored in the data files)"""
    return f'{database}{year % 100:02d}'


# Two encodings, one per variable:
#
#   year     -> a distinct, bright categorical hue, fixed per year. Year is the
#               dimension with eight levels, so it gets the channel that can
#               carry eight. An ordered light-to-dark ramp was tried first, but
#               it puts neighbouring years on neighbouring steps -- and the
#               default view is two neighbouring years, which came out as two
#               near-identical lines.
#   database -> line style alone (solid vs dashed). Two levels is exactly what
#               line style carries well, and it stays readable for colorblind
#               viewers and in black-and-white printing.
#
# The hue order below is the palette's validated one: on a white plot surface it
# clears the lightness band, chroma floor, colorblind separation (worst adjacent
# pair dE 9.1) and normal-vision floor. The order itself is the colorblind-safety
# mechanism -- reshuffling it measurably degrades those margins, so keep it as
# is when adding years. Three hues sit below 3:1 contrast on white, which is
# permitted here because every series is named in the legend.
YEAR_COLORS = ['#2a78d6',  # blue
               '#eb6834',  # orange
               '#1baf7a',  # aqua
               '#eda100',  # yellow
               '#e87ba4',  # magenta
               '#008300',  # green
               '#4a3aa7',  # violet
               '#e34948']  # red

DB_DASHES = {'ebird': 'solid', 'inat': 'dash'}

# Dictionary to map db_year to full names
db_year_fullname = {
    yr_db_key(db, yr): f'{label} {yr}'
    for db, label in DATABASES.items() for yr in YEARS
}

# Dictionary to map db_year to line color (colour is the year, not the database)
db_year_color_dict = {
    yr_db_key(db, yr): YEAR_COLORS[i % len(YEAR_COLORS)]
    for db in DATABASES for i, yr in enumerate(YEARS)
}

# Dictionary to map db_year to line style (the database's second encoding)
db_year_dash_dict = {
    yr_db_key(db, yr): dash
    for db, dash in DB_DASHES.items() for yr in YEARS
}


def db_year_line(db_year, width=3.5):
    """Line styling for one database-year trace."""
    return dict(
        width=width,
        color=db_year_color_dict.get(str(db_year), '#000000'),
        dash=db_year_dash_dict.get(str(db_year), 'solid'),
    )


def sort_db_years(db_years):
    """Order traces database-then-year so the legend groups eBird above iNat."""
    order = list(db_year_fullname)
    return sorted(db_years, key=lambda d: order.index(d) if d in order else len(order))


# The plots carry two unrelated kinds of key: the four season bands, which are
# fixed background context, and the database-years, which are the actual data.
# They get separate titled legend boxes stacked below the plot rather than one
# run of entries, so the seasons don't read as another set of series.
#
# Seasons live in Plotly's default legend and the data series in 'legend2';
# traces opt in via legend='legend2'. Separate boxes (rather than legend groups)
# keep each entry independently clickable.
SEASON_LEGEND = 'legend'
SERIES_LEGEND = 'legend2'


def legend_style(title, y, font_size=11):
    """A wrapping horizontal legend box placed below the plot at paper-y `y`."""
    return dict(
        title=dict(text=title, font=dict(size=12), side='top'),
        font=dict(size=font_size),
        itemsizing='constant',
        orientation='h',
        x=0.5,
        y=y,
        xanchor='center',
        yanchor='top',
    )


def season_legend(y, font_size=11):
    return legend_style('Season', y, font_size)


def series_legend(y, font_size=11):
    return legend_style('Database / Year', y, font_size)

# Function to convert day of year to date string
def day_of_year_to_date_str(day_of_year):
    """Converts numeric day to string in the form of 'Month Day'"""
    day_of_year = int(day_of_year)
    date = datetime(2023, 1, 1) + timedelta(days=day_of_year-1)
    return date.strftime('%b %d')


# Rectangular plot function
def rectangular_plot(bird_dict, birds_df, bird_ids, scale_type, max_y_value, show_legend_box=True):
    fig_rect = go.Figure()
    for bird_id in bird_ids:
        common_name = bird_dict[bird_id]
        df_filtered = birds_df[birds_df['AVIBASEID'] == bird_id].copy()  # Filter for specific bird
        week_1_data = df_filtered[df_filtered['week'] == 1].copy()  # Duplicate week 1 and add to end as week 53
        week_1_data['week'] = 53
        df_filtered = pd.concat([df_filtered, week_1_data], ignore_index=True)
        df_filtered['day'] = df_filtered['week'].apply(lambda w: (w - 1) * 7 + 1)  # Convert weeks to days

        seasonal_properties = [
            (0, 79, 'rgba(179, 131, 255, 0.16)', 'Winter'),
            (79, 171, 'rgba(0, 186, 56, 0.16)', 'Spring'),
            (171, 264, 'rgba(163, 165, 0, 0.16)', 'Summer'),
            (264, 355, 'rgba(229, 135, 0, 0.16)', 'Fall'),
            (355, 365, 'rgba(179, 131, 255, 0.16)', 'Winter')
        ]

        # Add colored rectangles for each season
        winter_added = False
        for xmin, xmax, color, season in seasonal_properties:
            show_legend = True
            legend_group = season
            if season == 'Winter':
                if winter_added:
                    show_legend = False
                else:
                    winter_added = True

            fig_rect.add_trace(go.Scatter(
                x=[xmin, xmax, xmax, xmin, xmin],
                y=[0, 0, 1, 1, 0],
                fill='toself',
                fillcolor=color,
                line=dict(color='rgba(0,0,0,0)'),
                hoverinfo='none',
                showlegend=show_legend,
                legendgroup=legend_group,  # Linking both Winter regions
                name=season
            ))

        # Create an interpolated trace for each db_year
        all_days = np.arange(1, 366)
        db_years_added = set()
        for db_year in sort_db_years(df_filtered['yr_db'].unique()):
            # Generate interpolated values for all days in the year
            df_db_year = df_filtered[df_filtered['yr_db'] == db_year]
            interp_func = interp1d(df_db_year['day'], df_db_year['count'], kind='quadratic', fill_value="extrapolate")
            interpolated_values = interp_func(all_days)
            
            # Determine if this db_year should be shown in the legend (prevents duplicates)
            show_legend = db_year not in db_years_added
            if show_legend:
                db_years_added.add(db_year)
            
            # Add trace to the figure
            fig_rect.add_trace(go.Scatter(
                x=all_days, 
                y=interpolated_values,
                mode='lines',
                name=db_year_fullname.get(db_year, db_year),
                line=db_year_line(db_year),
                legend=SERIES_LEGEND,
                showlegend=show_legend,
                hovertemplate='<b>%{text}</b>: %{y:.4f}<extra></extra>',
                text=[day_of_year_to_date_str(day) for day in all_days]
            ))

    # Add grey dashed line
    fig_rect.add_shape(type="line",
                       x0=1, x1=52 * 7, y0=1 / 52, y1=1 / 52,
                       line=dict(color="grey", dash='dash', width=3))

    # Determine scale of y-axis based on user input
    if scale_type == 'fixed':
        yaxis_range = [0, 0.12]
    else:
        yaxis_range = [0, max_y_value]

    # Create x-axis tick values and labels for Jan 1 and Seasons
    tickvals = [1, 79, 171, 264, 355]
    ticktext = [day_of_year_to_date_str(day) for day in tickvals]

    # Update plot with new x and y axis, remove zoom option, add legend
    fig_rect.update_layout(
        xaxis=dict(title='Date', title_font=dict(size=18), range=[1, 366], tickvals=tickvals, ticktext=ticktext),
        yaxis=dict(title='Relative Frequency of Bird Sighting', title_font=dict(size=18), range=yaxis_range),
        title=dict(text=f'{common_name}', x=0.5, xanchor='center'),
        dragmode='pan',
        modebar=dict(remove=['zoom', 'zoomIn', 'zoomOut', 'autoScale', 'resetScale']),
        showlegend=show_legend_box,
        legend=season_legend(y=-0.26, font_size=10),
        legend2=series_legend(y=-0.42, font_size=10),
        # Plotly auto-expands margins for tick labels, so keep these modest --
        # generous fixed margins swallow the plot on a narrow half-width figure.
        margin={'t': 60, 'l': 50, 'b': 300 if show_legend_box else 60, 'r': 20},
        height=760 if show_legend_box else 450
    )

    return fig_rect


# Circular plot function
def circular_plot(bird_dict, birds_df, bird_ids, scale_type, max_y_value, show_legend_box=True):
    for bird_id in bird_ids:
        common_name = bird_dict[bird_id]
        df_filtered = birds_df[birds_df['AVIBASEID'] == bird_id].copy()  # Filter for specific bird
        week_1_data = df_filtered[df_filtered['week'] == 1].copy()  # Duplicate week 1 and add to end as week 53
        week_1_data['week'] = 53
        df_filtered = pd.concat([df_filtered, week_1_data], ignore_index=True)
        df_filtered['day'] = df_filtered['week'].apply(lambda w: (w - 1) * 7 + 1)  # Convert weeks to days

        # Define color coding schemes for the seasons
        seasonal_properties = [
            (0, 79, 'rgba(179, 131, 255, 0.16)', 'Winter'),
            (79, 171, 'rgba(0, 186, 56, 0.16)', 'Spring'),
            (171, 264, 'rgba(163, 165, 0, 0.16)', 'Summer'),
            (264, 355, 'rgba(229, 135, 0, 0.16)', 'Fall'),
            (355, 365, 'rgba(179, 131, 255, 0.16)', 'Winter')
        ]

        # Polar plot
        df_filtered['week_rad'] = df_filtered['week'] * 2 * np.pi / 52
        fig_polar = go.Figure()

        # Add colored arcs for seasons
        winter_added = False
        for start_week, end_week, color, season in seasonal_properties:
            show_legend = True
            legend_group = season
            if season == 'Winter':
                if winter_added:
                    show_legend = False
                else:
                    winter_added = True
            start_deg = start_week * 360 / 364
            end_deg = end_week * 360 / 364
            theta = np.linspace(start_deg, end_deg, 100)
            r = np.ones_like(theta)

            fig_polar.add_trace(go.Scatterpolar(
                r=np.concatenate([[0], r, [0]]),
                theta=np.concatenate([[start_deg], theta, [end_deg]]),
                fill='toself',
                fillcolor=color,
                line=dict(color='rgba(0,0,0,0)'),
                hoverinfo='none',
                showlegend=show_legend,
                legendgroup=legend_group,  # Linking both Winter regions
                name=season
            ))

        # Create an interpolated trace for each db_year
        all_days = np.arange(1, 366)
        for db_year in sort_db_years(df_filtered['yr_db'].unique()):
            # Create interpolation counts
            df_db_year = df_filtered[df_filtered['yr_db'] == db_year]
            interp_func = interp1d(df_db_year['day'], df_db_year['count'], kind='quadratic', fill_value="extrapolate")
            interpolated_counts = interp_func(all_days)
            interpolated_theta = all_days * 360 / 365 
            
            # Add trace to the polar figure
            fig_polar.add_trace(go.Scatterpolar(
                r=interpolated_counts,
                theta=interpolated_theta,
                mode='lines',
                name=db_year_fullname.get(db_year, db_year),
                line=db_year_line(db_year),
                legend=SERIES_LEGEND,
                hovertemplate='<b>%{text}</b>: %{r:.4f}<extra></extra>',
                text=[day_of_year_to_date_str(day) for day in all_days]
            ))

        # Add Gray Dashed Line
        fig_polar.add_trace(go.Scatterpolar(
            r=[1 / 52] * 100, theta=np.linspace(0, 360, 100),
            mode='lines', line=dict(color='grey', dash='dash', width=3),
            showlegend=False, hoverinfo='none'
        ))

    # Determine radial axis range based on user input
    radial_range = [0, 0.12] if scale_type == 'fixed' else [0, max_y_value]

    # Ticks for Seasons and Jan 1
    tickvals = [1, 79, 171, 264, 355]
    ticktext = [day_of_year_to_date_str(day) for day in tickvals]

    # Edit Layout of Circular Graph (axis, title, and legend)
    fig_polar.update_layout(
        # Add x-axis ticks and labels
        polar=dict(
            radialaxis=dict(visible=True, range=radial_range, angle=90),
            angularaxis=dict(
                rotation=90,
                direction="clockwise",
                tickmode='array',
                tickvals=[0, 79/365*360, 171/365*360, 264/365*360, 355/365*360],
                ticktext=ticktext
            )
        ),
        # Add title
        title=dict(text=f'{common_name}', x=0.5, xanchor='center'),
        # Add x-axis label
        annotations=[
            dict(
                x=0.5,
                y=-0.09,  # kept above the wrapped legend below the plot
                xref='paper',
                yref='paper',
                showarrow=False,
                text='Date',
                font=dict(size=16)
            )],
        # Add legend
        showlegend=show_legend_box,
        legend=season_legend(y=-0.16, font_size=10),
        legend2=series_legend(y=-0.31, font_size=10),
        # Plotly auto-expands margins for the angular tick labels; a square-ish
        # figure keeps the polar plot from shrinking to fit a tall narrow box.
        margin={'t': 50, 'l': 40, 'b': 300 if show_legend_box else 60, 'r': 40},
        height=710 if show_legend_box else 430)
    return fig_polar


# Side-by-side plot functions
def create_sidebysideplot(bird_dict, birds_df, bird_id, scale_type='fixed'):
    common_name = bird_dict[bird_id]
    df_filtered = birds_df[birds_df['AVIBASEID'] == bird_id].copy()  # Filter for specific bird
    week_1_data = df_filtered[df_filtered['week'] == 1].copy()  # Duplicate week 1 and add to end as week 53
    week_1_data['week'] = 53
    df_filtered = pd.concat([df_filtered, week_1_data], ignore_index=True)
    df_filtered['day'] = df_filtered['week'].apply(lambda w: (w - 1) * 7 + 1)  # Convert weeks to days

    # Define color coding schemes for the seasons
    seasonal_dimensions = [
        (0, 79, 'rgba(179, 131, 255, 0.16)', 'Winter'),
        (79, 171, 'rgba(0, 186, 56, 0.16)', 'Spring'),
        (171, 264, 'rgba(163, 165, 0, 0.16)', 'Summer'),
        (264, 355, 'rgba(229, 135, 0, 0.16)', 'Fall'),
        (355, 365, 'rgba(179, 131, 255, 0.16)', 'Winter')
    ]

    # Create subplots: 1 row, 2 columns
    fig = make_subplots(rows=1, cols=2, subplot_titles=('Rectangular Plot', 'Polar Plot'), specs=[[{"type": "xy"}, {"type": "polar"}]])

    # Add colored spans for seasons in both plots
    added_seasons = set()
    for xmin, xmax, color, season in seasonal_dimensions:
        show_legend = season not in added_seasons
        added_seasons.add(season)
        fig.add_trace(go.Scatter(
            x=[xmin, xmax, xmax, xmin, xmin],
            y=[0, 0, 1, 1, 0],  # closing the polygon
            fill='toself',
            fillcolor=color,
            line=dict(color='rgba(0,0,0,0)'),
            hoverinfo='none',
            showlegend=show_legend,
            legendgroup=season,
            name=season
        ), row=1, col=1)
        fig.add_trace(go.Scatterpolar(
            r=[0, 1, 1, 0],
            theta=[xmin * 360 / 365, xmin * 360 / 365, xmax * 360 / 365, xmax * 360 / 365],
            fill='toself',
            fillcolor=color,
            line=dict(color='rgba(0,0,0,0)'),
            hoverinfo='none',
            showlegend=False,
            legendgroup=season,
            name=season
        ), row=1, col=2)

    # Create an interpolated trace for each db_year in the rectangular plot
    all_days = np.arange(0, 366)
    db_years_added = set()
    for db_year in sort_db_years(df_filtered['yr_db'].unique()):
        df_db_year = df_filtered[df_filtered['yr_db'] == db_year]
        interp_func = interp1d(df_db_year['day'], df_db_year['count'], kind='quadratic', fill_value="extrapolate")
        interpolated_counts = interp_func(all_days)

        show_legend = db_year not in db_years_added
        db_years_added.add(db_year)

        fig.add_trace(go.Scatter(
            x=all_days,
            y=interpolated_counts,
            mode='lines',
            name=db_year_fullname.get(db_year, db_year),
            line=db_year_line(db_year),
            legend=SERIES_LEGEND,
            showlegend=show_legend,
            legendgroup=str(db_year),
            hovertemplate='<b>%{text}</b>: %{y:.4f}<extra></extra>',
            text=[day_of_year_to_date_str(day) for day in all_days]
        ), row=1, col=1)

    # Create an interpolated trace for each db_year in the polar plot
    all_days = np.arange(1, 366)
    db_years_added = set()
    for db_year in sort_db_years(df_filtered['yr_db'].unique()):
        df_db_year = df_filtered[df_filtered['yr_db'] == db_year]
        interp_func = interp1d(df_db_year['day'], df_db_year['count'], kind='linear', fill_value="extrapolate")
        interpolated_counts = interp_func(all_days)
        interpolated_theta = all_days * 360 / 365

        show_legend = db_year not in db_years_added
        db_years_added.add(db_year)

        fig.add_trace(go.Scatterpolar(
            r=interpolated_counts,
            theta=interpolated_theta,
            mode='lines',
            name=db_year_fullname.get(db_year, db_year),
            line=db_year_line(db_year),
            legend=SERIES_LEGEND,
            hovertemplate='<b>%{text}</b>: %{r:.4f}<extra></extra>',
            text=[day_of_year_to_date_str(day) for day in all_days],
            showlegend=False,
            legendgroup=str(db_year)
        ), row=1, col=2)

    # Add Gray Dashed Line in the rectangular plot
    fig.add_shape(type="line",
                  x0=1, x1=53 * 7, y0=1 / 52, y1=1 / 52,
                  line=dict(color="grey", dash='dash', width=3), row=1, col=1)

    # Add Gray Dashed Line in the polar plot
    fig.add_trace(go.Scatterpolar(
        r=[1 / 52] * 100, theta=np.linspace(0, 360, 100),
        mode='lines', line=dict(color='grey', dash='dash', width=3),
        showlegend=False, hoverinfo='none'
    ), row=1, col=2)

    # Determine y-axis range based on user selection
    if scale_type == 'fixed':
        yaxis_range = [0, 0.12]
    else:
        yaxis_range = [0, df_filtered['count'].max() * 1.1]

    # Create x-axis tick values and labels for Jan 1 and Seasons
    tickvals = [1, 79, 171, 264, 355]
    ticktext = [day_of_year_to_date_str(day) for day in tickvals]

    # Update rectangular plot layout
    fig.update_xaxes(title_text='Date', title_font_size=14, range=[1, 366], 
                    tickvals=tickvals, ticktext=ticktext, tickfont_size=14, row=1, col=1)
    fig.update_yaxes(title_text='Relative Frequency of Bird Sighting', title_font_size=14,
                    tickfont_size=14, range=yaxis_range, row=1, col=1)

    # Update polar plot layout
    radial_range = [0, 0.12] if scale_type == 'fixed' else [0, df_filtered['count'].max() * 1.1]
    fig.update_layout(
        title=dict(
            text=f"<b>{common_name} Seasonality Pattern</b>",
            font=dict(size=22),
            x=0.5,
            xanchor='center'
        ),
        polar=dict(
            radialaxis=dict(visible=True, range=radial_range, angle=90),
            angularaxis=dict(
                rotation=90,
                direction="clockwise",
                tickmode='array',
                tickvals=[0, 79/365*360, 171/365*360, 264/365*360, 355/365*360],
                #font=dict(size=16),
                ticktext=ticktext
            )
        ),
        annotations=[
            dict(
                x=0.78,
                y=-0.08,  # kept above the wrapped legend below the plots
                xref='paper',
                yref='paper',
                showarrow=False,
                font=dict(size=16),
                text='Date'
            )],
        # stacked below both plots -- too many entries to sit between them
        legend=season_legend(y=-0.20),
        legend2=series_legend(y=-0.33),
        modebar=dict(
            remove=['zoom', 'zoomIn', 'zoomOut', 'autoScale', 'resetScale']
        )
    )
    fig.update_layout(
        margin={'t':80,'l':40,'b':210,'r':40},  # bottom margin holds both legend boxes
        height=640
    )

    return fig
