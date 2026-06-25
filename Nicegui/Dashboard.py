import socket
import io
import zipfile
import traceback
from datetime import datetime, timedelta
from typing import Dict, Optional

import psycopg2
import pandas as pd
from nicegui import ui, app, run

# Database queries
CHANNEL_QUERY = "SELECT channel_id, name FROM channel ORDER BY name;"

SAMPLES_QUERY = """
SELECT smpl_time, float_val, nanosecs
FROM sample
WHERE channel_id = %s
    AND smpl_time BETWEEN %s AND %s
ORDER BY smpl_time;
"""


# ---------------------------------------------------------------------------
# Standalone DB + data prep functions (outside class — safe for run.io_bound)
# ---------------------------------------------------------------------------

def _db_connect(params):
    """Connect to DB — runs in thread"""
    return psycopg2.connect(**params)


def _db_fetch_channels(conn):
    """Fetch all channels from DB — runs in thread"""
    cur = conn.cursor()
    cur.execute(CHANNEL_QUERY)
    rows = cur.fetchall()
    cur.close()
    return rows


def _db_fetch_and_prepare(conn, chan_ids, chan_names, start, end):
    """
    Fetch sample data AND prepare chart-ready data points — all in background thread.
    Returns: (data_dict of DataFrames, chart_data dict of prepared data points)
    """
    data_dict = {}
    chart_data = {}  # pre-built list of [isoformat_time, float_val] per channel
    cur = conn.cursor()

    for cid, name in zip(chan_ids, chan_names):
        cur.execute(SAMPLES_QUERY, (cid, start, end))
        rows = cur.fetchall()

        if not rows:
            data_dict[name] = pd.DataFrame(columns=['smpl_time', 'float_val', 'nanosecs'])
            chart_data[name] = []
            continue

        num_cols = len(rows[0])
        if num_cols == 3:
            df = pd.DataFrame(rows, columns=["smpl_time", "float_val", "nanosecs"])
        elif num_cols == 2:
            df = pd.DataFrame(rows, columns=["smpl_time", "float_val"])
        else:
            raise ValueError(f"Unexpected number of columns: {num_cols}")

        df['smpl_time'] = pd.to_datetime(df['smpl_time'])

        if 'nanosecs' not in df.columns:
            df['nanosecs'] = df['smpl_time'].dt.nanosecond

        # Timezone conversion
        try:
            if df['smpl_time'].dt.tz is None:
                df['smpl_time'] = df['smpl_time'].dt.tz_localize('UTC').dt.tz_convert('Asia/Kolkata')
            else:
                df['smpl_time'] = df['smpl_time'].dt.tz_convert('Asia/Kolkata')
            df['smpl_time'] = df['smpl_time'].dt.tz_localize(None)
        except Exception as tz_error:
            print(f"Timezone conversion warning for channel {name}: {tz_error}")

        data_dict[name] = df

        # Pre-build chart data points here in the thread (avoids iterrows in main thread)
        chart_data[name] = [
            [t.isoformat(), v]
            for t, v in zip(df['smpl_time'], df['float_val'])
        ]

    cur.close()
    return data_dict, chart_data


# ---------------------------------------------------------------------------
# Main App Class
# ---------------------------------------------------------------------------

class ChannelPlotterApp:
    def __init__(self):
        self.conn: Optional[psycopg2.extensions.connection] = None
        self.current_data: Dict[str, pd.DataFrame] = {}
        self.channels_data = []

        # UI elements
        self.channel_select = None
        self.start_date_picker = None
        self.end_date_picker = None
        self.start_time_picker = None
        self.end_time_picker = None
        self.plot_mode = None
        self.plot_container = None
        self.export_csv_btn = None
        self.export_separate_csv_btn = None

        # Dialog and connection inputs
        self.dialog = None
        self.host_input = None
        self.port_input = None
        self.db_input = None
        self.user_input = None
        self.password_input = None

    def setup_ui(self):
        ui.page_title('HistoView')

        with ui.header().classes('items-center justify-between'):
            ui.label('HistoView').classes('text-h4')


        with ui.row().classes('w-full gap-4'):
            with ui.column().classes('w-96 gap-4'):
                self._setup_connection_button()
                self._setup_channel_section()
                self._setup_date_range_section()
                self._setup_plot_options_section()
                self._setup_action_buttons()
                self._setup_export_buttons()

            with ui.column().classes('flex-1'):
                ui.label('Plot Area').classes('text-h6')
                self.plot_container = ui.element('div').classes('w-full h-full')
                with self.plot_container:
                    ui.label('Connect to database and plot data to see visualization').classes('text-gray-500')

        self._create_connection_dialog()

    def _setup_connection_button(self):
        with ui.card().classes('w-full'):
            ui.button('Connect to PostgreSQL', on_click=self.open_connection_dialog).classes('w-full')

    def _create_connection_dialog(self):
        with ui.dialog() as self.dialog, ui.card().classes('w-96'):
            ui.label('Database Connection').classes('text-h6 mb-4')

            self.host_input = ui.input('Host').classes('w-full')
            self.port_input = ui.input('Port', value='5432').classes('w-full')
            self.db_input = ui.input('Database').classes('w-full')
            self.user_input = ui.input('User').classes('w-full')
            self.password_input = ui.input(
                'Password',
                password=True,
                password_toggle_button=True
            ).classes('w-full')

            with ui.row().classes('w-full justify-end gap-2 mt-4'):
                ui.button('Cancel', on_click=self.dialog.close).props('flat')
                ui.button('Connect', on_click=self.on_connect_from_dialog).props('color=primary')

    def open_connection_dialog(self):
        self.dialog.open()

    async def on_connect_from_dialog(self):
        try:
            params = {
                "host": self.host_input.value.strip(),
                "port": int(self.port_input.value.strip()),
                "dbname": self.db_input.value.strip(),
                "user": self.user_input.value.strip(),
                "password": self.password_input.value,
                "keepalives": 1,
                "keepalives_idle": 30,
                "keepalives_interval": 10,
                "keepalives_count": 5,
                "connect_timeout": 10,
            }

            self.conn = await run.io_bound(_db_connect, params)
            await self.load_channels()
            self.dialog.close()
            ui.notify('Successfully connected to database', type='positive')

        except Exception as e:
            ui.notify(f'Connection error: {str(e)}', type='negative')
            self.conn = None

    def _setup_channel_section(self):
        with ui.card().classes('w-full'):
            ui.label('Channels (select one or more)').classes('text-h6')
            self.channel_select = ui.select(
                options=[],
                multiple=True,
                with_input=True
            ).classes('w-full').props('use-chips')
            ui.button('Refresh Channels', on_click=self.load_channels).classes('w-full')

    def _setup_date_range_section(self):
        with ui.card().classes('w-full'):
            ui.label('Date Range').classes('text-h6')

            now = datetime.now()
            start_default = now - timedelta(hours=24)

            ui.label('Start Date & Time:').classes('text-sm mt-2')
            with ui.row().classes('w-full gap-2'):
                self.start_date_picker = ui.date(
                    value=start_default.strftime('%Y-%m-%d')
                ).props('mask="YYYY-MM-DD"').classes('flex-1')
                self.start_time_picker = ui.time(
                    value=start_default.strftime('%H:%M:%S')
                ).props('mask="HH:mm:ss" with-seconds').classes('flex-1')

            ui.label('End Date & Time:').classes('text-sm mt-2')
            with ui.row().classes('w-full gap-2'):
                self.end_date_picker = ui.date(
                    value=now.strftime('%Y-%m-%d')
                ).props('mask="YYYY-MM-DD"').classes('flex-1')
                self.end_time_picker = ui.time(
                    value=now.strftime('%H:%M:%S')
                ).props('mask="HH:mm:ss" with-seconds').classes('flex-1')

    def _setup_plot_options_section(self):
        with ui.card().classes('w-full'):
            ui.label('Plot Options').classes('text-h6')
            ui.label('Plot Mode:')
            self.plot_mode = ui.radio(
                ['Single (overlay)', 'Separate subplots'],
                value='Single (overlay)'
            ).props('inline')
            self.plot_mode.on('update:model-value', self.update_export_buttons_visibility)

    def _setup_action_buttons(self):
        with ui.row().classes('w-full gap-2'):
            ui.button('Load Data & Plot', on_click=self.on_plot).classes('flex-1')
            ui.button('Clear Plot', on_click=self.clear_plot).classes('flex-1')

    def _setup_export_buttons(self):
        with ui.card().classes('w-full'):
            ui.label('Export Data').classes('text-h6')

            self.export_csv_btn = ui.button(
                'Export to CSV',
                on_click=self.export_to_csv
            ).classes('w-full')
            self.export_csv_btn.disable()

            self.export_separate_csv_btn = ui.button(
                'Export to Separate CSVs',
                on_click=self.export_to_separate_csvs
            ).classes('w-full')
            self.export_separate_csv_btn.disable()
            self.export_separate_csv_btn.set_visibility(False)

    def _show_save_dialog(self, default_filename: str, on_confirm):
        ext = '.zip' if default_filename.endswith('.zip') else '.csv'

        with ui.dialog() as save_dialog, ui.card().classes('w-96'):
            with ui.row().classes('items-center gap-2 mb-2'):
                ui.icon('save_alt').classes('text-primary text-2xl')
                ui.label('Save File').classes('text-h6')

            ui.separator()

            ui.label('Enter a name for your file:').classes('text-sm text-gray-500 mt-2')

            filename_input = ui.input(
                label='Filename',
                value=default_filename
            ).classes('w-full mt-1').props('clearable outlined')

            ui.label(f'File extension "{ext}" will be added automatically if missing.') \
              .classes('text-xs text-gray-400 mt-1')

            ui.separator().classes('mt-3')

            with ui.row().classes('w-full justify-end gap-2 mt-2'):
                ui.button('Cancel', on_click=save_dialog.close).props('flat')
                ui.button('Download', icon='download', on_click=lambda: [
                    on_confirm(filename_input.value),
                    save_dialog.close()
                ]).props('color=primary')

        save_dialog.open()

    async def load_channels(self):
        if not self.conn:
            ui.notify('Please connect to the database first', type='warning')
            return

        try:
            rows = await run.io_bound(_db_fetch_channels, self.conn)

            self.channels_data = [{'id': row[0], 'name': str(row[1])} for row in rows]
            channel_names = [ch['name'] for ch in self.channels_data]

            self.channel_select.options = channel_names
            self.channel_select.value = []  
            self.channel_select.update()

            ui.notify(f'Loaded {len(rows)} channels', type='positive')

        except Exception as e:
            ui.notify(f'Failed to fetch channels: {str(e)}', type='negative')

    def get_selected_channel_ids(self):
        selected_names = self.channel_select.value or []
        selected = [ch for ch in self.channels_data if ch['name'] in selected_names]
        return [ch['id'] for ch in selected], [ch['name'] for ch in selected]

    async def on_plot(self):
        if not self.conn:
            ui.notify('Please connect to the database first', type='warning')
            return

        chan_ids, chan_names = self.get_selected_channel_ids()
        if not chan_ids:
            ui.notify('Please select at least one channel', type='warning')
            return

        try:
            start_date_str = self.start_date_picker.value
            start_time_str = self.start_time_picker.value
            start = datetime.strptime(f"{start_date_str} {start_time_str}", '%Y-%m-%d %H:%M:%S')

            end_date_str = self.end_date_picker.value
            end_time_str = self.end_time_picker.value
            end = datetime.strptime(f"{end_date_str} {end_time_str}", '%Y-%m-%d %H:%M:%S')

            if start >= end:
                ui.notify('Start must be before end', type='warning')
                return

            # Show loading spinner
            self.plot_container.clear()
            with self.plot_container:
                with ui.column().classes('items-center justify-center w-full gap-4 mt-16'):
                    ui.spinner(size='xl')
                    ui.label('Fetching data, please wait...').classes('text-gray-500 text-lg')

            # Fetch data AND build chart points — all in background thread
            data_dict, chart_data = await run.io_bound(
                _db_fetch_and_prepare, self.conn, chan_ids, chan_names, start, end
            )

            total_points = sum(len(df) for df in data_dict.values() if not df.empty)
            ui.notify(f'Loaded {total_points:,} total points', type='info')

            # Pass pre-built chart_data to plot — no heavy work in main thread
            self.plot_data(chart_data, overlay=(self.plot_mode.value == 'Single (overlay)'))

            self.current_data = data_dict
            self.export_csv_btn.enable()
            self.export_separate_csv_btn.enable()
            self.update_export_buttons_visibility()

            ui.notify('Data plotted successfully', type='positive')

        except ValueError as e:
            ui.notify(f'Invalid date format: {str(e)}', type='negative')
        except Exception as e:
            ui.notify(f'Failed to fetch samples: {str(e)}', type='negative')
            traceback.print_exc()

    def clear_plot(self):
        self.plot_container.clear()
        with self.plot_container:
            ui.label('Connect to database and plot data to see visualization').classes('text-gray-500')

        self.current_data = {}
        self.export_csv_btn.disable()
        self.export_separate_csv_btn.disable()
        ui.notify('Plot cleared', type='info')

    def plot_data(self, chart_data: Dict[str, list], overlay: bool = True):
        """
        Plot using pre-built chart_data (list of [isoformat, value] per channel).
        No heavy computation here — just building EChart options and rendering.
        """
        self.plot_container.clear()

        with self.plot_container:
            if overlay:
                series_data = []

                for name, data_points in chart_data.items():
                    if not data_points:
                        continue

                    series_data.append({
                        'name': name,
                        'type': 'line',
                        'data': data_points,
                        'showSymbol': False,
                        'lineStyle': {'width': 1}
                    })

                echart_options = {
                    'title': {'text': 'Channel Data', 'left': 'center'},
                    'tooltip': {
                        'trigger': 'axis',
                        'axisPointer': {'type': 'cross'},
                        'formatter': '{b0}<br/>{a0}: {c0}'
                    },
                    'legend': {
                        'data': [s['name'] for s in series_data],
                        'top': 30,
                        'type': 'scroll'
                    },
                    'grid': {
                        'left': '3%',
                        'right': '4%',
                        'bottom': '10%',
                        'top': '15%',
                        'containLabel': True
                    },
                    'toolbox': {
                        'feature': {
                            'dataZoom': {'yAxisIndex': 'none'},
                            'restore': {},
                            'saveAsImage': {}
                        }
                    },
                    'xAxis': {
                        'type': 'time',
                        'boundaryGap': False,
                        'name': 'Time',
                        'axisLabel': {
                            'formatter': '{yyyy}-{MM}-{dd}\n{HH}:{mm}:{ss}'
                        }
                    },
                    'yAxis': {
                        'type': 'value',
                        'name': 'Value'
                    },
                    'dataZoom': [
                        {'type': 'inside', 'start': 0, 'end': 100},
                        {'start': 0, 'end': 100}
                    ],
                    'series': series_data
                }

                ui.echart(echart_options).classes('w-full h-[600px]')

            else:
                for name, data_points in chart_data.items():
                    if not data_points:
                        with ui.card().classes('w-full'):
                            ui.label(f'{name}: No data').classes('text-gray-500')
                        continue

                    echart_options = {
                        'title': {'text': name, 'left': 'center', 'textStyle': {'fontSize': 14}},
                        'tooltip': {
                            'trigger': 'axis',
                            'axisPointer': {'type': 'cross'},
                            'formatter': '{b0}<br/>Value: {c0}'
                        },
                        'grid': {
                            'left': '3%',
                            'right': '4%',
                            'bottom': '10%',
                            'top': '15%',
                            'containLabel': True
                        },
                        'toolbox': {
                            'feature': {
                                'dataZoom': {'yAxisIndex': 'none'},
                                'restore': {},
                                'saveAsImage': {}
                            }
                        },
                        'xAxis': {
                            'type': 'time',
                            'boundaryGap': False,
                            'axisLabel': {
                                'formatter': '{yyyy}-{MM}-{dd}\n{HH}:{mm}:{ss}'
                            }
                        },
                        'yAxis': {
                            'type': 'value',
                            'name': name
                        },
                        'dataZoom': [
                            {'type': 'inside', 'start': 0, 'end': 100},
                            {'start': 0, 'end': 100}
                        ],
                        'series': [{
                            'type': 'line',
                            'data': data_points,
                            'showSymbol': False,
                            'lineStyle': {'width': 1}
                        }]
                    }

                    ui.echart(echart_options).classes('w-full h-[300px]')

    def update_export_buttons_visibility(self, *args):
        if self.plot_mode.value == 'Separate subplots':
            self.export_separate_csv_btn.set_visibility(True)
        else:
            self.export_separate_csv_btn.set_visibility(False)

    async def export_to_csv(self):
        if not self.current_data:
            ui.notify('Please plot data first before exporting', type='warning')
            return

        try:
            all_data = []

            for channel_name, df in self.current_data.items():
                if df.empty:
                    continue

                temp_df = df.copy()
                temp_df['Channel'] = channel_name
                temp_df = temp_df.rename(columns={
                    'smpl_time': 'Time',
                    'float_val': 'Value'
                })
                all_data.append(temp_df[['Time', 'nanosecs', 'Channel', 'Value']])

            if not all_data:
                ui.notify('No data to export', type='warning')
                return

            combined_df = pd.concat(all_data, ignore_index=True)
            combined_df = combined_df.sort_values(['Time', 'Channel'])

            unique_times = sorted(combined_df['Time'].unique())
            result_df = pd.DataFrame({'Time': unique_times})

            for channel_name in sorted(combined_df['Channel'].unique()):
                channel_data = combined_df[combined_df['Channel'] == channel_name][
                    ['Time', 'nanosecs', 'Value']].copy()
                channel_data = channel_data.drop_duplicates(subset=['Time'], keep='first')

                result_df = result_df.merge(
                    channel_data.rename(columns={
                        'nanosecs': f'{channel_name}_nanosecs',
                        'Value': f'{channel_name}'
                    }),
                    on='Time',
                    how='left'
                )

            fill_columns = [col for col in result_df.columns if col != 'Time']
            result_df[fill_columns] = result_df[fill_columns].ffill()

            nanosecs_columns = [col for col in result_df.columns if col.endswith('_nanosecs')]
            result_df['Avg_nanosecs'] = result_df[nanosecs_columns].mean(axis=1).round().astype(int)
            result_df = result_df.drop(columns=nanosecs_columns)

            cols = result_df.columns.tolist()
            cols.remove('Avg_nanosecs')
            time_index = cols.index('Time')
            cols.insert(time_index + 1, 'Avg_nanosecs')
            result_df = result_df[cols]

            buffer = io.StringIO()
            result_df.to_csv(buffer, index=False)
            buffer.seek(0)
            csv_bytes = buffer.getvalue().encode()

            default_name = f"channel_data_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

            def do_download(fname: str):
                if not fname.strip():
                    fname = default_name
                if not fname.endswith('.csv'):
                    fname += '.csv'
                ui.download(csv_bytes, fname)
                ui.notify(f'Downloading as "{fname}"', type='positive')

            self._show_save_dialog(default_filename=default_name, on_confirm=do_download)

        except Exception as e:
            ui.notify(f'Failed to export data: {str(e)}', type='negative')
            traceback.print_exc()

    async def export_to_separate_csvs(self):
        if not self.current_data:
            ui.notify('Please plot data first before exporting', type='warning')
            return

        try:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            zip_buffer = io.BytesIO()
            exported_count = 0

            with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
                for channel_name, df in self.current_data.items():
                    if df.empty:
                        continue

                    safe_name = "".join(
                        c if c.isalnum() or c in (' ', '-', '_') else '_'
                        for c in channel_name
                    ).replace(' ', '_')

                    export_df = df.copy()
                    export_df = export_df.rename(columns={
                        'smpl_time': 'Time',
                        'float_val': channel_name
                    })

                    csv_buffer = io.StringIO()
                    export_df[['Time', 'nanosecs', channel_name]].to_csv(csv_buffer, index=False)
                    zf.writestr(f"{safe_name}_{timestamp}.csv", csv_buffer.getvalue())
                    exported_count += 1

            if exported_count == 0:
                ui.notify('No data to export', type='warning')
                return

            zip_buffer.seek(0)
            zip_bytes = zip_buffer.getvalue()

            default_name = f"channels_{timestamp}.zip"

            def do_download(fname: str):
                if not fname.strip():
                    fname = default_name
                if not fname.endswith('.zip'):
                    fname += '.zip'
                ui.download(zip_bytes, fname)
                ui.notify(f'Downloading as "{fname}"', type='positive')

            self._show_save_dialog(default_filename=default_name, on_confirm=do_download)

        except Exception as e:
            ui.notify(f'Failed to export data: {str(e)}', type='negative')
            traceback.print_exc()


# ---------------------------------------------------------------------------
# App entry point
# ---------------------------------------------------------------------------


APP_PORT = 8081 # define once

@app.on_startup
async def on_startup():
   

    try:
        hostname = socket.gethostname()
        local_ip = socket.gethostbyname(hostname)

    except Exception:
        local_ip = '0.0.0.0'

    
    print("\n" + "=" * 50)
    print("  HistoView Server Started!")
    print("=" * 50)
    print(f"  Local access   : http://127.0.0.1:{APP_PORT}")
    print(f"  Network access : http://{local_ip}:{APP_PORT}")
    print("=" * 50)
    print("  Press Ctrl+C to stop the server")
    print("=" * 50 + "\n")


@ui.page('/')
def main_page():
    plotter_app = ChannelPlotterApp()
    plotter_app.setup_ui()


if __name__ in {"__main__", "__mp_main__"}:
    ui.run(
        title='HistoView',
        port=APP_PORT,
        host='0.0.0.0',
        show=False,
        reload=False,
    )
