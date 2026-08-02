#![allow(non_snake_case)]
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};
use std::ffi::CStr;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::os::raw::{c_char, c_double, c_float};
use std::path::{Path, PathBuf};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use tungstenite::{client::connect_with_config, protocol::WebSocketConfig, Message};
use windows_sys::Win32::Foundation::{BOOL, HWND, LPARAM, TRUE};
use windows_sys::Win32::System::DataExchange::{
    CloseClipboard, EmptyClipboard, OpenClipboard, SetClipboardData,
};
use windows_sys::Win32::System::Memory::{GlobalAlloc, GlobalLock, GlobalUnlock, GMEM_MOVEABLE};
use windows_sys::Win32::System::Threading::GetCurrentProcessId;
use windows_sys::Win32::UI::Input::KeyboardAndMouse::{
    keybd_event, KEYEVENTF_KEYUP, VK_CONTROL, VK_RETURN, VK_V,
};
use windows_sys::Win32::UI::WindowsAndMessaging::{
    EnumChildWindows, EnumWindows, GetClassNameW, GetWindowTextLengthW, GetWindowTextW,
    GetWindowThreadProcessId, IsWindowVisible, SendMessageW, SetForegroundWindow, SetWindowTextW,
};

const BM_CLICK: u32 = 0x00F5;
const WM_COMMAND: u32 = 0x0111;
const IDOK: usize = 1;
const CF_UNICODETEXT: u32 = 13;
const PLASTICITY_WS_MAX_FRAME_SIZE: usize = 1024 << 20;
const PLASTICITY_WS_MAX_MESSAGE_SIZE: usize = 1024 << 20;

const MESSAGE_ADD_1: u32 = 1;
const MESSAGE_UPDATE_1: u32 = 2;
const MESSAGE_DELETE_1: u32 = 3;
const MESSAGE_LIST_ALL_1: u32 = 20;
const MESSAGE_LIST_VISIBLE_1: u32 = 22;
const MESSAGE_REFACET_SOME_1: u32 = 26;
const MESSAGE_PUT_SOME_1: u32 = 31;
const MESSAGE_HANDSHAKE_1: u32 = 100;

const OBJECT_SOLID: u32 = 0;
const OBJECT_SHEET: u32 = 1;
const OBJECT_GROUP: u32 = 2;
const FACET_SHAPE_CUT: u32 = 20501;
const DEFAULT_PUT_OPTIONS: u64 = 1 | (1 << 9);
const OWNED_OBJECT_PREFIX: &str = "PZB_";
const APP_NAME: &str = "PlasticityZBrushBridge";
const IMPORT_SCALE_LEVELS: [f32; 4] = [0.1, 1.0, 10.0, 100.0];

const GOZ_HEADER: &[u8] = b"GoZb 1.0 ZBrush GoZ Binary";
const GOZ_HEADER_PADDING: &[u8] = b"......";
const GOZ_TAG_OBJECT: u32 = 0x00000001;
const GOZ_TAG_NAME: &[u8] = b"\x89\x13\x00\x00";
const GOZ_TAG_VERTICES: &[u8] = b"\x11\x27\x00\x00";
const GOZ_TAG_FACES: &[u8] = b"\x21\x4e\x00\x00";
const GOZ_TRIANGLE_SENTINEL: u32 = 0xFFFFFFFF;

#[derive(Debug)]
struct MeshData {
    name: String,
    positions: Vec<f32>,
    indices: Vec<u32>,
    sizes: Vec<u32>,
}
#[derive(Clone, Debug)]
struct PlasticityObject {
    object_type: u32,
    id: u32,
    name: String,
}

#[derive(Debug)]
struct ImportMeshResult {
    mesh: MeshData,
    filename: String,
    stable_id: u32,
    version_id: u32,
}

#[derive(Clone, Debug, Default, Deserialize, Serialize)]
struct ImportedObjectMetadata {
    stable_id: u32,
    version_id: u32,
    name: String,
    #[serde(default)]
    original_name: String,
    goz_path: String,
    #[serde(default)]
    import_order: usize,
    #[serde(default)]
    zbrush_subtool_id: u64,
    #[serde(default = "default_import_scale")]
    import_scale: f32,
}

fn default_import_scale() -> f32 {
    1.0
}

#[derive(Clone, Debug)]
struct RefacetOptions {
    relative_to_bbox: bool,
    curve_chord_tolerance: f32,
    curve_chord_angle: f32,
    surface_plane_tolerance: f32,
    surface_plane_angle: f32,
    match_topology: bool,
    max_sides: u32,
    plane_angle: f32,
    min_width: f32,
    max_width: f32,
    curve_chord_max: f32,
    shape: u32,
}

impl Default for RefacetOptions {
    fn default() -> Self {
        Self {
            relative_to_bbox: true,
            curve_chord_tolerance: 0.01,
            curve_chord_angle: 0.35,
            surface_plane_tolerance: 0.01,
            surface_plane_angle: 0.35,
            match_topology: true,
            max_sides: 3,
            plane_angle: 0.0,
            min_width: 0.0,
            max_width: 0.0,
            curve_chord_max: 0.0,
            shape: FACET_SHAPE_CUT,
        }
    }
}
impl RefacetOptions {
    fn signature(&self) -> String {
        format!(
            "relative_to_bbox={},curve_chord_tolerance={:.6},curve_chord_angle={:.6},surface_plane_tolerance={:.6},surface_plane_angle={:.6},match_topology={},max_sides={},plane_angle={:.6},min_width={:.6},max_width={:.6},curve_chord_max={:.6},shape={}",
            self.relative_to_bbox,
            self.curve_chord_tolerance,
            self.curve_chord_angle,
            self.surface_plane_tolerance,
            self.surface_plane_angle,
            self.match_topology,
            self.max_sides,
            self.plane_angle,
            self.min_width,
            self.max_width,
            self.curve_chord_max,
            self.shape
        )
    }
}

struct ImportFromPlasticityRequest {
    bridge_dir: PathBuf,
    server: String,
    quality: String,
    has_zbrush_plasticity_subtools: bool,
    zbrush_stable_ids: Option<HashSet<u32>>,
    scene_subtool_ids: Option<Vec<u64>>,
    options: RefacetOptions,
    auto_refacet: bool,
    import_scale: f32,
}
#[derive(Debug, Default, Serialize)]
struct ImportIncrementalPlan {
    added: Vec<u32>,
    changed: Vec<u32>,
    unchanged: Vec<u32>,
    deleted: Vec<u32>,
}

impl ImportIncrementalPlan {
    fn import_count(&self) -> usize {
        self.added.len() + self.changed.len()
    }
}

#[derive(Debug, Default, Deserialize, Serialize)]
struct BridgeMetadata {
    #[serde(default)]
    plasticity_filename: String,
    #[serde(default)]
    plasticity_stable_id: u32,
    #[serde(default)]
    plasticity_version_id: u32,
    #[serde(default)]
    zbrush_tool_name: String,
    #[serde(default)]
    last_operation: String,
    #[serde(default)]
    last_obj_path: String,
    #[serde(default)]
    goz_application: String,
    #[serde(default)]
    goz_project_path: String,
    #[serde(default)]
    last_goz_object: String,
    #[serde(default)]
    last_import_quality: String,
    #[serde(default)]
    last_refacet_signature: String,
    #[serde(default)]
    import_objects: Vec<ImportedObjectMetadata>,
}

#[no_mangle]
pub extern "C" fn pzb_ping(
    optional_text_input: *const c_char,
    optional_number_input: c_double,
    _input_memory_block: *mut c_char,
    _output_memory_block: *mut c_char,
) -> c_float {
    match std::panic::catch_unwind(|| write_ping(optional_text_input, optional_number_input)) {
        Ok(Ok(())) => 42.0,
        _ => -1.0,
    }
}

#[no_mangle]
pub extern "C" fn pzb_prepare_text_dialog(
    optional_text_input: *const c_char,
    _optional_number_input: c_double,
    _input_memory_block: *mut c_char,
    _output_memory_block: *mut c_char,
) -> c_float {
    match std::panic::catch_unwind(|| prepare_text_dialog(optional_text_input)) {
        Ok(Ok(())) => 1.0,
        Ok(Err(_)) => -1.0,
        Err(_) => -2.0,
    }
}
#[no_mangle]
pub extern "C" fn pzb_send_to_plasticity(
    optional_text_input: *const c_char,
    _optional_number_input: c_double,
    _input_memory_block: *mut c_char,
    _output_memory_block: *mut c_char,
) -> c_float {
    let start = Instant::now();
    match std::panic::catch_unwind(|| send_to_plasticity(optional_text_input, start)) {
        Ok(Ok(())) => 1.0,
        Ok(Err(error)) => {
            let (bridge_dir, _) = parse_send_input(optional_text_input);
            let error_text = error.to_string();
            let _ = write_failure_result(&bridge_dir, &error_text, start);
            let _ = append_log(
                &bridge_dir,
                &format!("send_to_plasticity failed error={}", error_text),
            );
            plasticity_error_result_code(&error_text)
        }
        Err(_) => -2.0,
    }
}
#[no_mangle]
pub extern "C" fn pzb_import_from_plasticity(
    optional_text_input: *const c_char,
    optional_number_input: c_double,
    _input_memory_block: *mut c_char,
    _output_memory_block: *mut c_char,
) -> c_float {
    let start = Instant::now();
    match std::panic::catch_unwind(|| {
        import_from_plasticity(optional_text_input, optional_number_input, start)
    }) {
        Ok(Ok(count)) => count as c_float,
        Ok(Err(error)) => {
            let (bridge_dir, _, _, _, _, _) = parse_import_input(optional_text_input);
            let error_text = error.to_string();
            let _ = write_import_failure_result(&bridge_dir, &error_text, start);
            let _ = append_log(
                &bridge_dir,
                &format!("import_from_plasticity failed error={}", error_text),
            );
            plasticity_error_result_code(&error_text)
        }
        Err(_) => -2.0,
    }
}

#[no_mangle]
pub extern "C" fn pzb_import_from_plasticity_auto_refacet(
    optional_text_input: *const c_char,
    optional_number_input: c_double,
    _input_memory_block: *mut c_char,
    _output_memory_block: *mut c_char,
) -> c_float {
    let start = Instant::now();
    match std::panic::catch_unwind(|| {
        import_from_plasticity_auto_refacet(optional_text_input, optional_number_input, start)
    }) {
        Ok(Ok(count)) => count as c_float,
        Ok(Err(error)) => {
            let bridge_dir = parse_import_auto_refacet_input(optional_text_input).bridge_dir;
            let error_text = error.to_string();
            let _ = write_import_failure_result(&bridge_dir, &error_text, start);
            let _ = append_log(
                &bridge_dir,
                &format!(
                    "import_from_plasticity_auto_refacet failed error={}",
                    error_text
                ),
            );
            plasticity_error_result_code(&error_text)
        }
        Err(_) => -2.0,
    }
}

#[no_mangle]
pub extern "C" fn pzb_reimport_active_from_plasticity(
    optional_text_input: *const c_char,
    optional_number_input: c_double,
    _input_memory_block: *mut c_char,
    _output_memory_block: *mut c_char,
) -> c_float {
    let start = Instant::now();
    match std::panic::catch_unwind(|| {
        reimport_active_from_plasticity(optional_text_input, optional_number_input, start)
    }) {
        Ok(Ok(count)) => count as c_float,
        Ok(Err(error)) => {
            let (bridge_dir, _, _, _, _) = parse_reimport_active_input(optional_text_input);
            let error_text = error.to_string();
            let _ = write_refacet_failure_result(&bridge_dir, &error_text, start);
            let _ = append_log(
                &bridge_dir,
                &format!(
                    "reimport_active_from_plasticity failed error={}",
                    error_text
                ),
            );
            plasticity_error_result_code(&error_text)
        }
        Err(_) => -2.0,
    }
}

#[no_mangle]
pub extern "C" fn pzb_refacet_from_plasticity(
    optional_text_input: *const c_char,
    optional_number_input: c_double,
    _input_memory_block: *mut c_char,
    _output_memory_block: *mut c_char,
) -> c_float {
    let start = Instant::now();
    match std::panic::catch_unwind(|| {
        refacet_from_plasticity(optional_text_input, optional_number_input, start)
    }) {
        Ok(Ok(count)) => count as c_float,
        Ok(Err(error)) => {
            let (bridge_dir, _, _, _, _, _) = parse_refacet_input(optional_text_input);
            let error_text = error.to_string();
            let _ = write_refacet_failure_result(&bridge_dir, &error_text, start);
            let _ = append_log(
                &bridge_dir,
                &format!("refacet_from_plasticity failed error={}", error_text),
            );
            plasticity_error_result_code(&error_text)
        }
        Err(_) => -2.0,
    }
}

#[no_mangle]
pub extern "C" fn pzb_ensure_bridge_dir(
    optional_text_input: *const c_char,
    _optional_number_input: c_double,
    _input_memory_block: *mut c_char,
    _output_memory_block: *mut c_char,
) -> c_float {
    match std::panic::catch_unwind(|| ensure_bridge_dir(optional_text_input)) {
        Ok(Ok(())) => 1.0,
        Ok(Err(_)) => -1.0,
        Err(_) => -2.0,
    }
}

#[no_mangle]
pub extern "C" fn pzb_trace(
    optional_text_input: *const c_char,
    _optional_number_input: c_double,
    _input_memory_block: *mut c_char,
    _output_memory_block: *mut c_char,
) -> c_float {
    match std::panic::catch_unwind(|| trace_from_zscript(optional_text_input)) {
        Ok(Ok(())) => 1.0,
        Ok(Err(_)) => -1.0,
        Err(_) => -2.0,
    }
}

#[no_mangle]
pub extern "C" fn pzb_record_imported_subtool(
    optional_text_input: *const c_char,
    _optional_number_input: c_double,
    _input_memory_block: *mut c_char,
    _output_memory_block: *mut c_char,
) -> c_float {
    match std::panic::catch_unwind(|| record_imported_subtool(optional_text_input)) {
        Ok(Ok(())) => 1.0,
        Ok(Err(error)) => {
            let (bridge_dir, _, _) = parse_record_imported_subtool_input(optional_text_input);
            let _ = append_log(
                &bridge_dir,
                &format!("record_imported_subtool failed error={}", error),
            );
            -1.0
        }
        Err(_) => -2.0,
    }
}

#[no_mangle]
pub extern "C" fn pzb_clear_refacet_state(
    optional_text_input: *const c_char,
    _optional_number_input: c_double,
    _input_memory_block: *mut c_char,
    _output_memory_block: *mut c_char,
) -> c_float {
    match std::panic::catch_unwind(|| clear_refacet_state(optional_text_input)) {
        Ok(Ok(deleted)) => deleted as c_float + 1.0,
        Ok(Err(error)) => {
            let (bridge_dir, _) = parse_clear_refacet_state_input(optional_text_input);
            let _ = append_log(
                &bridge_dir,
                &format!("clear_refacet_state failed error={}", error),
            );
            -1.0
        }
        Err(_) => -2.0,
    }
}

fn prepare_text_dialog(ptr: *const c_char) -> Result<(), Box<dyn std::error::Error>> {
    let text = read_c_string(ptr).unwrap_or_else(|| "Plasticity".to_owned());
    let text = if text.trim().is_empty() {
        "Plasticity".to_owned()
    } else {
        text.trim().to_owned()
    };
    thread::spawn(move || auto_submit_next_zbrush_dialog(text));
    Ok(())
}

fn auto_submit_next_zbrush_dialog(text: String) {
    let process_id = unsafe { GetCurrentProcessId() };
    for _ in 0..80 {
        thread::sleep(Duration::from_millis(50));
        if let Some(hwnd) = find_owned_popup_window(process_id) {
            if submit_folder_title_dialog(hwnd, &text) {
                return;
            }
        }
    }
}

fn find_owned_popup_window(process_id: u32) -> Option<HWND> {
    let mut search = WindowSearch {
        process_id,
        hwnd: std::ptr::null_mut(),
    };
    unsafe {
        EnumWindows(
            Some(enum_owned_popup_windows),
            &mut search as *mut WindowSearch as LPARAM,
        );
    }
    if search.hwnd.is_null() {
        None
    } else {
        Some(search.hwnd)
    }
}

struct WindowSearch {
    process_id: u32,
    hwnd: HWND,
}

unsafe extern "system" fn enum_owned_popup_windows(hwnd: HWND, lparam: LPARAM) -> BOOL {
    let search = &mut *(lparam as *mut WindowSearch);
    if IsWindowVisible(hwnd) == 0 {
        return TRUE;
    }

    let mut window_process_id = 0_u32;
    GetWindowThreadProcessId(hwnd, &mut window_process_id);
    if window_process_id != search.process_id {
        return TRUE;
    }

    let title = window_title(hwnd);
    if title.contains("Please enter Folder title") || window_has_folder_title_edit(hwnd) {
        search.hwnd = hwnd;
        return 0;
    }

    TRUE
}

fn window_has_folder_title_edit(hwnd: HWND) -> bool {
    let controls = find_folder_title_controls(hwnd);
    !controls.edit.is_null()
}

fn submit_folder_title_dialog(hwnd: HWND, text: &str) -> bool {
    let controls = find_folder_title_controls(hwnd);
    if controls.edit.is_null() || set_clipboard_text(text).is_err() {
        return false;
    }
    unsafe {
        SetForegroundWindow(hwnd);
        SetWindowTextW(controls.edit, wide_text("").as_ptr());
        thread::sleep(Duration::from_millis(100));
        send_ctrl_v();
        thread::sleep(Duration::from_millis(300));
        if !controls.ok_button.is_null() {
            SendMessageW(controls.ok_button, BM_CLICK, 0, 0);
        }
        SendMessageW(hwnd, WM_COMMAND, IDOK, 0);
        keybd_event(VK_RETURN as u8, 0, 0, 0);
        keybd_event(VK_RETURN as u8, 0, KEYEVENTF_KEYUP, 0);
    }
    true
}

fn find_folder_title_controls(hwnd: HWND) -> ChildSearch {
    let mut search = ChildSearch {
        edit: std::ptr::null_mut(),
        ok_button: std::ptr::null_mut(),
    };
    unsafe {
        EnumChildWindows(
            hwnd,
            Some(enum_folder_title_children),
            &mut search as *mut ChildSearch as LPARAM,
        );
    }
    search
}

struct ChildSearch {
    edit: HWND,
    ok_button: HWND,
}

unsafe extern "system" fn enum_folder_title_children(hwnd: HWND, lparam: LPARAM) -> BOOL {
    let search = &mut *(lparam as *mut ChildSearch);
    let class_name = window_class_name(hwnd);
    let title = window_title(hwnd);
    if class_name.contains("Edit") {
        search.edit = hwnd;
    }
    if class_name.contains("Button") && title == "OK" {
        search.ok_button = hwnd;
    }
    TRUE
}

fn send_ctrl_v() {
    unsafe {
        keybd_event(VK_CONTROL as u8, 0, 0, 0);
        keybd_event(VK_V as u8, 0, 0, 0);
        keybd_event(VK_V as u8, 0, KEYEVENTF_KEYUP, 0);
        keybd_event(VK_CONTROL as u8, 0, KEYEVENTF_KEYUP, 0);
    }
}

fn wide_text(text: &str) -> Vec<u16> {
    let mut wide: Vec<u16> = text.encode_utf16().collect();
    wide.push(0);
    wide
}

fn set_clipboard_text(text: &str) -> Result<(), Box<dyn std::error::Error>> {
    let wide = wide_text(text);
    let bytes = wide.len() * std::mem::size_of::<u16>();
    unsafe {
        if OpenClipboard(std::ptr::null_mut()) == 0 {
            return Err("Failed to open clipboard".into());
        }
        EmptyClipboard();
        let handle = GlobalAlloc(GMEM_MOVEABLE, bytes);
        if handle.is_null() {
            CloseClipboard();
            return Err("Failed to allocate clipboard memory".into());
        }
        let locked = GlobalLock(handle) as *mut u16;
        if locked.is_null() {
            CloseClipboard();
            return Err("Failed to lock clipboard memory".into());
        }
        std::ptr::copy_nonoverlapping(wide.as_ptr(), locked, wide.len());
        GlobalUnlock(handle);
        if SetClipboardData(CF_UNICODETEXT, handle).is_null() {
            CloseClipboard();
            return Err("Failed to set clipboard data".into());
        }
        CloseClipboard();
    }
    Ok(())
}

unsafe fn window_class_name(hwnd: HWND) -> String {
    let mut buffer = vec![0_u16; 256];
    let copied = GetClassNameW(hwnd, buffer.as_mut_ptr(), buffer.len() as i32);
    String::from_utf16_lossy(&buffer[..copied as usize])
}

unsafe fn window_title(hwnd: HWND) -> String {
    let length = GetWindowTextLengthW(hwnd);
    if length <= 0 {
        return String::new();
    }
    let mut buffer = vec![0_u16; length as usize + 1];
    let copied = GetWindowTextW(hwnd, buffer.as_mut_ptr(), buffer.len() as i32);
    String::from_utf16_lossy(&buffer[..copied as usize])
}

fn send_to_plasticity(
    optional_text_input: *const c_char,
    start: Instant,
) -> Result<(), Box<dyn std::error::Error>> {
    let (bridge_dir, server) = parse_send_input(optional_text_input);
    fs::create_dir_all(bridge_dir.join("results"))?;
    append_log(
        &bridge_dir,
        &format!(
            "send_to_plasticity start server={} bridge_dir={}",
            server,
            bridge_dir.display()
        ),
    )?;

    let obj_path = bridge_dir.join("zbrush_to_plasticity.obj");
    let metadata_path = bridge_dir.join("bridge_metadata.json");
    let mut metadata = load_metadata(&metadata_path)?;
    let mut mesh = read_obj(&obj_path)?;
    zbrush_obj_export_to_plasticity(&mut mesh);

    let filename = if metadata.plasticity_filename.is_empty() {
        "ZBrush".to_owned()
    } else {
        metadata.plasticity_filename.clone()
    };
    let existing_id = metadata.plasticity_stable_id;
    let (stable_id, version_id) = put_mesh(&server, &mesh, &filename, existing_id)?;

    metadata.plasticity_filename = filename;
    metadata.plasticity_stable_id = stable_id;
    metadata.plasticity_version_id = version_id;
    metadata.zbrush_tool_name = mesh.name.clone();
    metadata.last_operation = "send_to_plasticity".to_owned();
    metadata.last_obj_path = obj_path.to_string_lossy().into_owned();
    save_metadata(&metadata_path, &metadata)?;

    let elapsed_ms = start.elapsed().as_secs_f64() * 1000.0;
    let json = format!(
        "{{\n  \"ok\": true,\n  \"operation\": \"send_to_plasticity_native\",\n  \"elapsed_ms\": {:.3},\n  \"server\": \"{}\",\n  \"obj_path\": \"{}\",\n  \"stable_id\": {},\n  \"version_id\": {},\n  \"vertices\": {},\n  \"faces\": {}\n}}\n",
        elapsed_ms,
        escape_json(&server),
        escape_json(&obj_path.to_string_lossy()),
        stable_id,
        version_id,
        mesh.positions.len() / 3,
        mesh.sizes.len()
    );
    fs::write(
        bridge_dir
            .join("results")
            .join("send_to_plasticity_native.json"),
        json,
    )?;
    append_log(&bridge_dir, &format!("send_to_plasticity ok stable_id={} version_id={} vertices={} faces={} elapsed_ms={:.3}", stable_id, version_id, mesh.positions.len() / 3, mesh.sizes.len(), elapsed_ms))?;
    Ok(())
}

fn reimport_active_from_plasticity(
    optional_text_input: *const c_char,
    optional_number_input: c_double,
    start: Instant,
) -> Result<usize, Box<dyn std::error::Error>> {
    let import_scale = parse_import_scale(optional_number_input)?;
    let (bridge_dir, server, quality, stable_id, zbrush_subtool_id) =
        parse_reimport_active_input(optional_text_input);
    if stable_id == 0 || zbrush_subtool_id == 0 {
        return Err(format!(
            "Invalid active reimport target stable_id={} zbrush_subtool_id={}",
            stable_id, zbrush_subtool_id
        )
        .into());
    }
    fs::create_dir_all(bridge_dir.join("results"))?;
    append_log(
        &bridge_dir,
        &format!(
            "reimport_active_from_plasticity start server={} quality={} scale={} stable_id={} zbrush_subtool_id={} bridge_dir={}",
            server,
            quality,
            import_scale,
            stable_id,
            zbrush_subtool_id,
            bridge_dir.display()
        ),
    )?;

    let options = quality_refacet_options(&quality);
    let results = fetch_plasticity_meshes_by_ids(&server, &[stable_id], &options)?;
    if results.len() != 1 {
        return Err(format!(
            "Plasticity returned {} active reimport mesh items for stable_id={}",
            results.len(),
            stable_id
        )
        .into());
    }
    write_active_reimport_artifacts(
        &bridge_dir,
        &server,
        &quality,
        stable_id,
        zbrush_subtool_id,
        results,
        import_scale,
        start,
    )
}

fn refacet_from_plasticity(
    optional_text_input: *const c_char,
    optional_number_input: c_double,
    start: Instant,
) -> Result<usize, Box<dyn std::error::Error>> {
    let import_scale = parse_import_scale(optional_number_input)?;
    let (bridge_dir, server, target_ids, options, active_subtool_id, _) =
        parse_refacet_input(optional_text_input);
    fs::create_dir_all(bridge_dir.join("results"))?;
    if target_ids.is_empty() {
        return Err("Refacet requires at least one Plasticity stable ID".into());
    }
    append_log(
        &bridge_dir,
        &format!(
            "refacet_from_plasticity start server={} scale={} ids={:?} active_subtool_id={} bridge_dir={} max_sides={} tolerance={} angle={}",
            server,
            import_scale,
            target_ids,
            active_subtool_id,
            bridge_dir.display(),
            options.max_sides,
            options.surface_plane_tolerance,
            options.surface_plane_angle
        ),
    )?;

    let results = fetch_plasticity_meshes_by_ids(&server, &target_ids, &options)?;
    if results.is_empty() {
        return Err(format!(
            "Plasticity returned no refacet mesh items for {:?}",
            target_ids
        )
        .into());
    }
    write_refacet_import_artifacts(
        &bridge_dir,
        &server,
        &target_ids,
        results,
        active_subtool_id,
        import_scale,
        start,
    )
}

fn import_from_plasticity(
    optional_text_input: *const c_char,
    optional_number_input: c_double,
    start: Instant,
) -> Result<usize, Box<dyn std::error::Error>> {
    let import_scale = parse_import_scale(optional_number_input)?;
    let (
        bridge_dir,
        server,
        quality,
        has_zbrush_plasticity_subtools,
        zbrush_stable_ids,
        scene_subtool_ids,
    ) = parse_import_input(optional_text_input);
    let options = quality_refacet_options(&quality);
    import_from_plasticity_with_options(
        ImportFromPlasticityRequest {
            bridge_dir,
            server,
            quality,
            has_zbrush_plasticity_subtools,
            zbrush_stable_ids,
            scene_subtool_ids,
            options,
            auto_refacet: false,
            import_scale,
        },
        start,
    )
}

fn import_from_plasticity_auto_refacet(
    optional_text_input: *const c_char,
    optional_number_input: c_double,
    start: Instant,
) -> Result<usize, Box<dyn std::error::Error>> {
    let mut request = parse_import_auto_refacet_input(optional_text_input);
    request.import_scale = parse_import_scale(optional_number_input)?;
    import_from_plasticity_with_options(request, start)
}

fn import_from_plasticity_with_options(
    request: ImportFromPlasticityRequest,
    start: Instant,
) -> Result<usize, Box<dyn std::error::Error>> {
    let ImportFromPlasticityRequest {
        bridge_dir,
        server,
        quality,
        mut has_zbrush_plasticity_subtools,
        mut zbrush_stable_ids,
        scene_subtool_ids,
        options,
        auto_refacet,
        import_scale,
    } = request;

    fs::create_dir_all(bridge_dir.join("results"))?;
    append_log(
        &bridge_dir,
        &format!(
            "import_from_plasticity start server={} quality={} auto_refacet={} scale={} bridge_dir={} max_sides={} tolerance={} angle={}",
            server,
            quality,
            auto_refacet,
            import_scale,
            bridge_dir.display(),
            options.max_sides,
            options.surface_plane_tolerance,
            options.surface_plane_angle
        ),
    )?;

    let current_refacet_signature = options.signature();
    let results = fetch_plasticity_meshes(&server, &options)?;
    if results.is_empty() {
        return Err("Plasticity returned no refaceted mesh items".into());
    }

    let metadata_path = bridge_dir.join("bridge_metadata.json");
    let previous_metadata = load_metadata(&metadata_path)?;
    if let Some(scene_subtool_ids) = &scene_subtool_ids {
        let (scene_has_zbrush, matched_stable_ids) =
            translate_scene_subtool_ids_for_import(&previous_metadata, scene_subtool_ids);
        has_zbrush_plasticity_subtools = scene_has_zbrush;
        zbrush_stable_ids = Some(matched_stable_ids.clone());
        append_log(
            &bridge_dir,
            &format!(
                "import scene subtool ids count={} matched_stable_ids={} has_zbrush={}",
                scene_subtool_ids.len(),
                format_stable_ids_for_log(&matched_stable_ids),
                has_zbrush_plasticity_subtools
            ),
        )?;
    }
    let filename = results[0].filename.clone();
    let plasticity_file_changed = has_zbrush_plasticity_subtools
        && is_different_plasticity_file(&previous_metadata.plasticity_filename, &filename);
    let filtered_previous_import_objects: Vec<ImportedObjectMetadata>;
    let previous_import_objects = if has_zbrush_plasticity_subtools {
        if let Some(zbrush_stable_ids) = &zbrush_stable_ids {
            filtered_previous_import_objects = previous_metadata
                .import_objects
                .iter()
                .filter(|item| zbrush_stable_ids.contains(&item.stable_id))
                .cloned()
                .collect();
            append_log(
                &bridge_dir,
                &format!(
                    "import using ZBrush scene stable IDs count={} metadata_count={} matched_count={}",
                    zbrush_stable_ids.len(),
                    previous_metadata.import_objects.len(),
                    filtered_previous_import_objects.len()
                ),
            )?;
            filtered_previous_import_objects.as_slice()
        } else {
            previous_metadata.import_objects.as_slice()
        }
    } else {
        append_log(
            &bridge_dir,
            "import forcing full import because ZBrush scene has no Plasticity SubTools",
        )?;
        &[]
    };
    if plasticity_file_changed {
        append_log(
            &bridge_dir,
            &format!(
                "import forcing full refresh because Plasticity filename changed from {:?} to {:?}",
                previous_metadata.plasticity_filename, filename
            ),
        )?;
    }
    let mut incremental_plan =
        build_import_incremental_plan(previous_import_objects, &results, import_scale);
    let previous_refacet_signature = previous_metadata.last_refacet_signature.trim();
    // Old metadata can have imported objects but no signature; refresh once to establish a baseline.
    let missing_refacet_signature_baseline = has_zbrush_plasticity_subtools
        && !previous_import_objects.is_empty()
        && previous_refacet_signature.is_empty();
    let signature_changed = should_force_full_refresh(
        has_zbrush_plasticity_subtools,
        previous_import_objects.is_empty(),
        previous_refacet_signature,
        &current_refacet_signature,
    );
    if signature_changed || missing_refacet_signature_baseline {
        if missing_refacet_signature_baseline {
            append_log(
                &bridge_dir,
                &format!(
                    "import forcing full refresh because refacet signature baseline is missing prev={:?} cur={:?}",
                    previous_refacet_signature, current_refacet_signature
                ),
            )?;
        } else {
            append_log(
                &bridge_dir,
                &format!(
                    "import forcing full refresh because refacet signature changed prev={:?} cur={:?}",
                    previous_refacet_signature, current_refacet_signature
                ),
            )?;
        }
        incremental_plan = ImportIncrementalPlan {
            added: results
                .iter()
                .filter(|current| {
                    !previous_import_objects
                        .iter()
                        .any(|previous| previous.stable_id == current.stable_id)
                })
                .map(|item| item.stable_id)
                .collect(),
            changed: results
                .iter()
                .filter(|current| {
                    previous_import_objects
                        .iter()
                        .any(|previous| previous.stable_id == current.stable_id)
                })
                .map(|item| item.stable_id)
                .collect(),
            unchanged: Vec::new(),
            deleted: previous_import_objects
                .iter()
                .filter(|item| {
                    !results
                        .iter()
                        .any(|current| current.stable_id == item.stable_id)
                })
                .map(|item| item.stable_id)
                .collect(),
        };
    } else {
        append_log(
            &bridge_dir,
            &format!(
                "import refacet signature unchanged, using incremental plan prev={:?} cur={:?}",
                previous_refacet_signature, current_refacet_signature
            ),
        )?;
    }
    let previous_by_id: HashMap<u32, &ImportedObjectMetadata> = previous_import_objects
        .iter()
        .map(|item| (item.stable_id, item))
        .collect();
    let force_replace_all_existing_plasticity =
        has_zbrush_plasticity_subtools && plasticity_file_changed;
    if force_replace_all_existing_plasticity {
        incremental_plan = ImportIncrementalPlan {
            added: Vec::new(),
            changed: results.iter().map(|item| item.stable_id).collect(),
            unchanged: Vec::new(),
            deleted: previous_import_objects
                .iter()
                .filter(|item| {
                    !results
                        .iter()
                        .any(|current| current.stable_id == item.stable_id)
                })
                .map(|item| item.stable_id)
                .collect(),
        };
    }
    let import_ids: HashSet<u32> = incremental_plan
        .added
        .iter()
        .chain(incremental_plan.changed.iter())
        .copied()
        .collect();
    let delete_stable_ids: Vec<u32> = if force_replace_all_existing_plasticity {
        Vec::new()
    } else {
        incremental_plan
            .changed
            .iter()
            .chain(incremental_plan.deleted.iter())
            .copied()
            .collect()
    };
    write_import_incremental_plan(&bridge_dir, &incremental_plan)?;
    if force_replace_all_existing_plasticity {
        write_force_replace_import_subtool_actions(&bridge_dir, &previous_metadata.import_objects)?;
    } else {
        write_incremental_import_subtool_actions(
            &bridge_dir,
            &delete_stable_ids,
            previous_import_objects,
        )?;
    }
    append_log(
        &bridge_dir,
        &format!(
            "import incremental plan added={} changed={} unchanged={} deleted={}",
            incremental_plan.added.len(),
            incremental_plan.changed.len(),
            incremental_plan.unchanged.len(),
            incremental_plan.deleted.len()
        ),
    )?;

    let paths = default_goz_paths();
    ensure_goz_dirs(&paths)?;
    cleanup_owned_goz_artifacts(&paths.project_dir)?;
    write_gob_variables(&paths.project_dir)?;

    let mut object_list = String::new();
    let mut imported = Vec::new();
    let mut result_items = String::new();
    let mut last_goz = String::new();
    cleanup_previous_import_artifacts(&bridge_dir, &paths.project_dir)?;

    for (index, mut item) in results.into_iter().enumerate() {
        let should_import = import_ids.contains(&item.stable_id);
        plasticity_to_zbrush(&mut item.mesh, import_scale);
        let original_name = item.mesh.name.clone();
        let display_name = owned_goz_file_stem(
            item.stable_id,
            &sanitize_zbrush_subtool_name(&original_name),
        );
        item.mesh.name = display_name.clone();
        let base_path = paths.project_dir.join(&display_name);
        let goz_path = path_with_suffix(&base_path, ".GoZ");
        let ztn_path = path_with_suffix(&base_path, ".ztn");
        let goz_text = path_to_goz_text(&goz_path, false);

        if should_import {
            atomic_write_goz(&goz_path, &item.mesh)?;
            atomic_write_text(&ztn_path, &path_to_goz_text(&base_path, false))?;
            object_list.push_str(&path_to_goz_text(&base_path, false));
            object_list.push('\n');
            last_goz = goz_text.clone();
            append_log(
                &bridge_dir,
                &format!(
                    "import wrote goz={} stable_id={} version_id={} vertices={} faces={}",
                    last_goz,
                    item.stable_id,
                    item.version_id,
                    item.mesh.positions.len() / 3,
                    item.mesh.sizes.len()
                ),
            )?;
        } else {
            append_log(
                &bridge_dir,
                &format!(
                    "import skipped unchanged stable_id={} version_id={}",
                    item.stable_id, item.version_id
                ),
            )?;
        }

        if index > 0 {
            result_items.push_str(",\n");
        }
        result_items.push_str(&format!(
            "    {{\"stable_id\": {}, \"version_id\": {}, \"name\": \"{}\", \"original_name\": \"{}\", \"goz_path\": \"{}\", \"needs_import\": {}, \"vertices\": {}, \"faces\": {}}}",
            item.stable_id,
            item.version_id,
            escape_json(&display_name),
            escape_json(&original_name),
            escape_json(&goz_text),
            if should_import { "true" } else { "false" },
            item.mesh.positions.len() / 3,
            item.mesh.sizes.len()
        ));
        imported.push(ImportedObjectMetadata {
            stable_id: item.stable_id,
            version_id: item.version_id,
            name: display_name.clone(),
            original_name,
            goz_path: goz_text,
            import_order: index,
            zbrush_subtool_id: previous_by_id
                .get(&item.stable_id)
                .map(|previous| previous.zbrush_subtool_id)
                .unwrap_or(0),
            import_scale,
        });
    }

    write_import_object_list(
        &paths.object_list_path,
        &object_list,
        incremental_plan.import_count(),
    )?;

    let mut metadata = previous_metadata;
    metadata.plasticity_filename = filename.clone();
    metadata.plasticity_stable_id = imported.first().map(|item| item.stable_id).unwrap_or(0);
    metadata.plasticity_version_id = imported.first().map(|item| item.version_id).unwrap_or(0);
    metadata.last_operation = if auto_refacet {
        "import_from_plasticity_auto_refacet".to_owned()
    } else {
        "import_from_plasticity_native".to_owned()
    };
    metadata.last_import_quality = quality.clone();
    metadata.last_refacet_signature = current_refacet_signature.clone();
    metadata.goz_application = APP_NAME.to_owned();
    metadata.goz_project_path = path_to_goz_text(&paths.project_dir, true);
    metadata.last_goz_object = last_goz.clone();
    metadata.import_objects = imported;
    save_metadata(&metadata_path, &metadata)?;

    let elapsed_ms = start.elapsed().as_secs_f64() * 1000.0;
    let json = format!(
        "{{\n  \"ok\": true,\n  \"operation\": \"{}\",\n  \"elapsed_ms\": {:.3},\n  \"server\": \"{}\",\n  \"quality\": \"{}\",\n  \"scale\": {},\n  \"auto_refacet\": {},\n  \"refacet_options\": {},\n  \"filename\": \"{}\",\n  \"object_list_path\": \"{}\",\n  \"incremental_plan_path\": \"{}\",\n  \"incremental_plan\": {{\n    \"added\": {},\n    \"changed\": {},\n    \"unchanged\": {},\n    \"deleted\": {},\n    \"import_count\": {}\n  }},\n  \"objects\": [\n{}\n  ]\n}}\n",
        if auto_refacet { "import_from_plasticity_auto_refacet" } else { "import_from_plasticity_native" },
        elapsed_ms,
        escape_json(&server),
        escape_json(&quality),
        import_scale,
        if auto_refacet { "true" } else { "false" },
        refacet_options_json(&options),
        escape_json(&filename),
        escape_json(&paths.object_list_path.to_string_lossy()),
        escape_json(&bridge_dir.join("results").join("import_incremental_plan.json").to_string_lossy()),
        incremental_plan.added.len(),
        incremental_plan.changed.len(),
        incremental_plan.unchanged.len(),
        incremental_plan.deleted.len(),
        incremental_plan.import_count(),
        result_items
    );
    fs::write(
        bridge_dir
            .join("results")
            .join("import_from_plasticity_native.json"),
        json,
    )?;
    append_log(
        &bridge_dir,
        &format!(
            "import_from_plasticity ok scale={} import_count={} total_count={} object_list={} elapsed_ms={:.3}",
            import_scale,
            incremental_plan.import_count(),
            metadata.import_objects.len(),
            paths.object_list_path.display(),
            elapsed_ms
        ),
    )?;
    Ok(incremental_plan.import_count())
}

fn fetch_plasticity_meshes(
    server: &str,
    options: &RefacetOptions,
) -> Result<Vec<ImportMeshResult>, Box<dyn std::error::Error>> {
    let mut socket = connect_plasticity(server)?;
    let mut message_id = 0_u32;
    handshake(&mut socket, &mut message_id)?;
    let (mut filename, mut objects) =
        list_mesh_objects(&mut socket, MESSAGE_LIST_VISIBLE_1, &mut message_id)?;
    if objects.is_empty() {
        let fallback = list_mesh_objects(&mut socket, MESSAGE_LIST_ALL_1, &mut message_id)?;
        filename = fallback.0;
        objects = fallback.1;
    }
    if objects.is_empty() {
        return Err("Plasticity returned no visible or available mesh objects".into());
    }
    let object_ids: Vec<u32> = objects.iter().map(|object| object.id).collect();
    refacet_some(
        &mut socket,
        &filename,
        &object_ids,
        options,
        &mut message_id,
        &objects,
    )
}

fn fetch_plasticity_meshes_by_ids(
    server: &str,
    target_ids: &[u32],
    options: &RefacetOptions,
) -> Result<Vec<ImportMeshResult>, Box<dyn std::error::Error>> {
    let mut socket = connect_plasticity(server)?;
    let mut message_id = 0_u32;
    handshake(&mut socket, &mut message_id)?;
    let (filename, objects) = list_mesh_objects(&mut socket, MESSAGE_LIST_ALL_1, &mut message_id)?;
    let by_id: HashMap<u32, PlasticityObject> = objects
        .into_iter()
        .filter(|object| object.object_type == OBJECT_SOLID || object.object_type == OBJECT_SHEET)
        .map(|object| (object.id, object))
        .collect();
    let mut selected = Vec::new();
    let mut missing = Vec::new();
    for id in target_ids {
        match by_id.get(id) {
            Some(object) => selected.push(object.clone()),
            None => missing.push(*id),
        }
    }
    if !missing.is_empty() {
        return Err(format!("Plasticity mesh IDs not found for refacet: {:?}", missing).into());
    }
    refacet_some(
        &mut socket,
        &filename,
        target_ids,
        options,
        &mut message_id,
        &selected,
    )
}

fn put_mesh(
    server: &str,
    mesh: &MeshData,
    filename: &str,
    existing_stable_id: u32,
) -> Result<(u32, u32), Box<dyn std::error::Error>> {
    let mut socket = connect_plasticity(server)?;
    let mut message_id = 0_u32;
    handshake(&mut socket, &mut message_id)?;

    let payload = build_put_some_payload(mesh, filename, existing_stable_id);
    send_message(&mut socket, MESSAGE_PUT_SOME_1, &payload, &mut message_id)?;
    let response = recv_binary(&mut socket)?;
    decode_put_some_result(&response)
}

type PlasticitySocket =
    tungstenite::WebSocket<tungstenite::stream::MaybeTlsStream<std::net::TcpStream>>;

#[allow(deprecated)]
fn plasticity_websocket_config() -> WebSocketConfig {
    WebSocketConfig {
        max_message_size: Some(PLASTICITY_WS_MAX_MESSAGE_SIZE),
        max_frame_size: Some(PLASTICITY_WS_MAX_FRAME_SIZE),
        ..WebSocketConfig::default()
    }
}

fn connect_plasticity(server: &str) -> Result<PlasticitySocket, Box<dyn std::error::Error>> {
    let (socket, _) = connect_with_config(
        format!("ws://{}", server),
        Some(plasticity_websocket_config()),
        3,
    )?;
    Ok(socket)
}

fn plasticity_error_result_code(error: &str) -> c_float {
    match import_failure_kind(error) {
        "connection" => -10.0,
        "no_mesh" => -20.0,
        "plasticity_api" | "size_limit" => -30.0,
        _ => -1.0,
    }
}

fn import_failure_kind(error: &str) -> &'static str {
    if is_plasticity_connection_error(error) {
        "connection"
    } else if is_no_mesh_error(error) {
        "no_mesh"
    } else if is_websocket_size_limit_error(error) {
        "size_limit"
    } else if is_plasticity_api_error(error) {
        "plasticity_api"
    } else {
        "unknown"
    }
}

fn is_plasticity_connection_error(error: &str) -> bool {
    let normalized = error.to_ascii_lowercase();
    normalized.contains("connection refused")
        || normalized.contains("failed to connect")
        || normalized.contains("unable to connect")
        || normalized.contains("could not connect")
        || normalized.contains("tcp connect error")
        || normalized.contains("os error 10061")
        || normalized.contains("os error 10060")
        || normalized.contains("actively refused")
        || normalized.contains("connection timed out")
        || normalized.contains("timed out")
        || normalized.contains("could not resolve")
}

fn is_no_mesh_error(error: &str) -> bool {
    error
        .to_ascii_lowercase()
        .contains("no visible or available mesh objects")
}

fn is_plasticity_api_error(error: &str) -> bool {
    let normalized = error.to_ascii_lowercase();
    normalized.contains("forcibly closed")
        || normalized.contains("connection reset")
        || normalized.contains("refacet_some")
        || normalized.contains("plasticity refacet")
}

fn handshake(
    socket: &mut PlasticitySocket,
    message_id: &mut u32,
) -> Result<(), Box<dyn std::error::Error>> {
    send_message(socket, MESSAGE_HANDSHAKE_1, &[], message_id)?;
    let response = recv_binary(socket)?;
    let (msg_type, _, mut offset) = read_header(&response)?;
    if msg_type != MESSAGE_HANDSHAKE_1 {
        return Err(format!("Unexpected handshake response type: {}", msg_type).into());
    }
    let count = read_u32(&response, &mut offset)?;
    for _ in 0..count {
        let _ = read_u32(&response, &mut offset)?;
    }
    Ok(())
}

fn list_mesh_objects(
    socket: &mut PlasticitySocket,
    message_type: u32,
    message_id: &mut u32,
) -> Result<(String, Vec<PlasticityObject>), Box<dyn std::error::Error>> {
    send_message(socket, message_type, &[], message_id)?;
    let response = recv_binary(socket)?;
    let (msg_type, _, mut offset) = read_header(&response)?;
    if msg_type != message_type {
        return Err(format!("Unexpected list response type: {}", msg_type).into());
    }
    let code = read_u32(&response, &mut offset)?;
    if code != 200 {
        return Err(format!("Plasticity list failed with code {}", code).into());
    }
    let (filename, objects) = decode_transaction(&response, offset)?;
    let mesh_objects = objects
        .into_iter()
        .filter(|object| object.object_type == OBJECT_SOLID || object.object_type == OBJECT_SHEET)
        .collect();
    Ok((filename, mesh_objects))
}

fn refacet_some(
    socket: &mut PlasticitySocket,
    filename: &str,
    object_ids: &[u32],
    options: &RefacetOptions,
    message_id: &mut u32,
    source_objects: &[PlasticityObject],
) -> Result<Vec<ImportMeshResult>, Box<dyn std::error::Error>> {
    let mut payload = Vec::new();
    push_str(&mut payload, filename);
    push_u32(&mut payload, object_ids.len() as u32);
    for id in object_ids {
        push_u32(&mut payload, *id);
    }
    push_u32(&mut payload, if options.relative_to_bbox { 1 } else { 0 });
    push_f32(&mut payload, options.curve_chord_tolerance);
    push_f32(&mut payload, options.curve_chord_angle);
    push_f32(&mut payload, options.surface_plane_tolerance);
    push_f32(&mut payload, options.surface_plane_angle);
    push_u32(&mut payload, if options.match_topology { 1 } else { 0 });
    push_u32(&mut payload, options.max_sides);
    push_f32(&mut payload, options.plane_angle);
    push_f32(&mut payload, options.min_width);
    push_f32(&mut payload, options.max_width);
    push_f32(&mut payload, options.curve_chord_max);
    push_u32(&mut payload, options.shape);
    send_message(socket, MESSAGE_REFACET_SOME_1, &payload, message_id)?;
    let response = recv_binary(socket)?;
    decode_refacet_result(&response, source_objects)
}

fn decode_transaction(
    message: &[u8],
    mut offset: usize,
) -> Result<(String, Vec<PlasticityObject>), Box<dyn std::error::Error>> {
    let filename = read_str(message, &mut offset)?;
    let _file_version = read_u32(message, &mut offset)?;
    let item_count = read_u32(message, &mut offset)?;
    let mut objects = Vec::new();
    for _ in 0..item_count {
        let item_length = read_u32(message, &mut offset)? as usize;
        if offset + item_length > message.len() {
            return Err(
                "Unexpected end of Plasticity response while reading transaction item".into(),
            );
        }
        let item = &message[offset..offset + item_length];
        offset += item_length;
        objects.extend(decode_message_item(item)?);
    }
    Ok((filename, objects))
}

fn decode_message_item(item: &[u8]) -> Result<Vec<PlasticityObject>, Box<dyn std::error::Error>> {
    let mut offset = 0;
    let msg_type = read_u32(item, &mut offset)?;
    if msg_type == MESSAGE_DELETE_1 {
        return Ok(Vec::new());
    }
    if msg_type != MESSAGE_ADD_1 && msg_type != MESSAGE_UPDATE_1 {
        return Err(format!("Unexpected transaction item type: {}", msg_type).into());
    }
    let count = read_u32(item, &mut offset)?;
    let mut objects = Vec::new();
    for _ in 0..count {
        let object_type = read_u32(item, &mut offset)?;
        let id = read_u32(item, &mut offset)?;
        let _version = read_u32(item, &mut offset)?;
        let _parent_id = read_i32(item, &mut offset)?;
        let _material_id = read_i32(item, &mut offset)?;
        let _flags = read_u32(item, &mut offset)?;
        let name = read_str(item, &mut offset)?;
        if object_type == OBJECT_SOLID || object_type == OBJECT_SHEET {
            skip_f32_triplets(item, &mut offset)?;
            skip_i32_triplets(item, &mut offset)?;
            skip_f32_triplets(item, &mut offset)?;
            skip_i32_array(item, &mut offset)?;
            skip_i32_array(item, &mut offset)?;
        } else if object_type != OBJECT_GROUP {
            // Unknown non-mesh item type: keep basic data and assume it has no mesh arrays.
        }
        objects.push(PlasticityObject {
            object_type,
            id,
            name,
        });
    }
    Ok(objects)
}

fn decode_refacet_result(
    message: &[u8],
    source_objects: &[PlasticityObject],
) -> Result<Vec<ImportMeshResult>, Box<dyn std::error::Error>> {
    let (msg_type, _, mut offset) = read_header(message)?;
    if msg_type != MESSAGE_REFACET_SOME_1 {
        return Err(format!("Unexpected refacet response type: {}", msg_type).into());
    }
    let code = read_u32(message, &mut offset)?;
    if code != 200 {
        return Err(format!("Plasticity REFACET_SOME failed with code {}", code).into());
    }
    let filename = read_str(message, &mut offset)?;
    let _file_version = read_u32(message, &mut offset)?;
    let item_count = read_u32(message, &mut offset)?;
    let mut results = Vec::new();
    for index in 0..item_count {
        let stable_id = read_u32(message, &mut offset)?;
        let version_id = read_u32(message, &mut offset)?;
        let face_facets = read_i32_array(message, &mut offset)?;
        let positions = read_f32_array(message, &mut offset)?;
        let raw_indices = read_i32_array(message, &mut offset)?;
        let mut indices = Vec::with_capacity(raw_indices.len());
        for value in raw_indices {
            if value < 0 {
                return Err(format!("Plasticity returned negative face index: {}", value).into());
            }
            indices.push(value as u32);
        }
        skip_f32_array(message, &mut offset)?;
        skip_i32_array(message, &mut offset)?;
        skip_i32_array(message, &mut offset)?;
        let sizes = sizes_from_face_facets(&face_facets, indices.len())?;
        let source_name = source_objects
            .get(index as usize)
            .map(|object| object.name.as_str())
            .unwrap_or("plasticity");
        let name = if source_name.trim().is_empty() {
            format!("plasticity_{}", stable_id)
        } else {
            source_name.to_owned()
        };
        results.push(ImportMeshResult {
            mesh: MeshData {
                name,
                positions,
                indices,
                sizes,
            },
            filename: filename.clone(),
            stable_id,
            version_id,
        });
    }
    Ok(results)
}
fn build_put_some_payload(mesh: &MeshData, filename: &str, existing_stable_id: u32) -> Vec<u8> {
    let mut msg = Vec::new();
    push_str(&mut msg, filename);
    push_u32(&mut msg, 0);
    push_u32(&mut msg, 1);
    push_str(&mut msg, "zbrush-current-tool");
    push_str(&mut msg, &mesh.name);
    push_str(&mut msg, "");
    push_u32(&mut msg, existing_stable_id);
    msg.extend_from_slice(&DEFAULT_PUT_OPTIONS.to_le_bytes());
    push_u32(&mut msg, (mesh.positions.len() / 3) as u32);
    for value in &mesh.positions {
        msg.extend_from_slice(&value.to_le_bytes());
    }
    push_u32(&mut msg, mesh.sizes.len() as u32);
    push_u32(&mut msg, mesh.indices.len() as u32);
    for value in &mesh.indices {
        push_u32(&mut msg, *value);
    }
    for value in &mesh.sizes {
        push_u32(&mut msg, *value);
    }
    msg
}

fn decode_put_some_result(message: &[u8]) -> Result<(u32, u32), Box<dyn std::error::Error>> {
    let (msg_type, _, mut offset) = read_header(message)?;
    if msg_type != MESSAGE_PUT_SOME_1 {
        return Err(format!("Unexpected PUT_SOME response type: {}", msg_type).into());
    }
    let code = read_u32(message, &mut offset)?;
    let group_count = read_u32(message, &mut offset)?;
    for _ in 0..group_count {
        let _ = read_str(message, &mut offset)?;
        let _ = read_u32(message, &mut offset)?;
    }
    let item_count = read_u32(message, &mut offset)?;
    let mut first = None;
    for _ in 0..item_count {
        let _ = read_str(message, &mut offset)?;
        let stable_id = read_u32(message, &mut offset)?;
        let version_id = read_u32(message, &mut offset)?;
        if first.is_none() {
            first = Some((stable_id, version_id));
        }
    }
    if code != 200 {
        return Err(format!("Plasticity PUT_SOME failed with code {}", code).into());
    }
    let (stable_id, version_id) =
        first.ok_or("Plasticity PUT_SOME succeeded but returned no item ids")?;
    if stable_id == 0 || version_id == 0 {
        return Err(format!(
            "Plasticity PUT_SOME returned invalid item ids: stable_id={} version_id={}",
            stable_id, version_id
        )
        .into());
    }
    Ok((stable_id, version_id))
}

fn read_obj(path: &Path) -> Result<MeshData, Box<dyn std::error::Error>> {
    let text = fs::read_to_string(path)?;
    let mut name = path
        .file_stem()
        .and_then(|v| v.to_str())
        .unwrap_or("ZBrush")
        .to_owned();
    let mut positions = Vec::new();
    let mut indices = Vec::new();
    let mut sizes = Vec::new();
    for raw in text.lines() {
        let line = raw.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let parts: Vec<&str> = line.split_whitespace().collect();
        match parts.as_slice() {
            ["o", rest @ ..] if !rest.is_empty() => name = rest.join(" "),
            ["v", x, y, z, ..] => {
                positions.push(x.parse::<f32>()?);
                positions.push(y.parse::<f32>()?);
                positions.push(z.parse::<f32>()?);
            }
            ["f", verts @ ..] if verts.len() >= 3 => {
                for token in verts {
                    let first = token.split('/').next().ok_or("empty OBJ face token")?;
                    let index = first.parse::<i64>()?;
                    if index <= 0 {
                        return Err(format!("OBJ face index must be positive: {}", token).into());
                    }
                    indices.push((index - 1) as u32);
                }
                sizes.push(verts.len() as u32);
            }
            _ => {}
        }
    }
    if positions.is_empty() || indices.is_empty() {
        return Err(format!("OBJ has no usable mesh data: {}", path.display()).into());
    }
    Ok(MeshData {
        name,
        positions,
        indices,
        sizes,
    })
}

fn write_goz(path: &Path, mesh: &MeshData) -> Result<(), Box<dyn std::error::Error>> {
    validate_mesh(mesh, path)?;
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let object_name = format!("GoZMesh_{}", mesh.name);
    let object_name_bytes = object_name.as_bytes();
    let vertex_count = (mesh.positions.len() / 3) as u64;
    let face_count = mesh.sizes.len() as u64;
    let mut payload = Vec::new();
    payload.extend_from_slice(GOZ_HEADER);
    payload.extend_from_slice(GOZ_HEADER_PADDING);
    push_u32(&mut payload, GOZ_TAG_OBJECT);
    push_u32(&mut payload, object_name_bytes.len() as u32 + 16);
    payload.extend_from_slice(&1_u64.to_le_bytes());
    payload.extend_from_slice(object_name_bytes);
    payload.extend_from_slice(GOZ_TAG_NAME);
    push_u32(&mut payload, 20);
    payload.extend_from_slice(&1_u64.to_le_bytes());
    push_u32(&mut payload, 0);
    payload.extend_from_slice(GOZ_TAG_VERTICES);
    push_u32(&mut payload, mesh.positions.len() as u32 * 4 + 16);
    payload.extend_from_slice(&vertex_count.to_le_bytes());
    for value in &mesh.positions {
        push_f32(&mut payload, *value);
    }
    payload.extend_from_slice(GOZ_TAG_FACES);
    push_u32(&mut payload, mesh.sizes.len() as u32 * 4 * 4 + 16);
    payload.extend_from_slice(&face_count.to_le_bytes());
    let mut offset = 0_usize;
    for size in &mesh.sizes {
        let end = offset + *size as usize;
        let face = &mesh.indices[offset..end];
        offset = end;
        match *size {
            3 => {
                push_u32(&mut payload, face[0]);
                push_u32(&mut payload, face[1]);
                push_u32(&mut payload, face[2]);
                push_u32(&mut payload, GOZ_TRIANGLE_SENTINEL);
            }
            4 => {
                push_u32(&mut payload, face[0]);
                push_u32(&mut payload, face[1]);
                push_u32(&mut payload, face[2]);
                push_u32(&mut payload, face[3]);
            }
            other => {
                return Err(format!(
                    "GoZ only supports triangle and quad faces; got {} in {}",
                    other,
                    path.display()
                )
                .into())
            }
        }
    }
    payload.extend_from_slice(&[0_u8; 16]);
    fs::write(path, payload)?;
    Ok(())
}

fn validate_mesh(mesh: &MeshData, path: &Path) -> Result<(), Box<dyn std::error::Error>> {
    if mesh.positions.len() % 3 != 0 {
        return Err(format!(
            "Mesh positions length is not divisible by 3 in {}: {}",
            path.display(),
            mesh.positions.len()
        )
        .into());
    }
    let expected: u32 = mesh.sizes.iter().sum();
    if expected as usize != mesh.indices.len() {
        return Err(format!(
            "Mesh face sizes do not match index count in {}: {} != {}",
            path.display(),
            expected,
            mesh.indices.len()
        )
        .into());
    }
    Ok(())
}
fn zbrush_obj_export_to_plasticity(mesh: &mut MeshData) {
    for point in mesh.positions.chunks_exact_mut(3) {
        let x = point[0];
        let y = point[1];
        let z = point[2];
        point[0] = x;
        point[1] = -z;
        point[2] = y;
    }
}
fn plasticity_to_zbrush(mesh: &mut MeshData, import_scale: f32) {
    for point in mesh.positions.chunks_exact_mut(3) {
        let x = point[0];
        let y = point[1];
        let z = point[2];
        point[0] = x * import_scale;
        point[1] = -z * import_scale;
        point[2] = y * import_scale;
    }
}

fn write_active_reimport_artifacts(
    bridge_dir: &Path,
    server: &str,
    quality: &str,
    stable_id: u32,
    zbrush_subtool_id: u64,
    results: Vec<ImportMeshResult>,
    import_scale: f32,
    start: Instant,
) -> Result<usize, Box<dyn std::error::Error>> {
    let metadata_path = bridge_dir.join("bridge_metadata.json");
    let previous_metadata = load_metadata(&metadata_path)?;
    let previous_by_id: HashMap<u32, &ImportedObjectMetadata> = previous_metadata
        .import_objects
        .iter()
        .map(|item| (item.stable_id, item))
        .collect();
    let filename = results
        .first()
        .map(|item| item.filename.clone())
        .unwrap_or_else(|| previous_metadata.plasticity_filename.clone());
    let paths = default_goz_paths();
    ensure_goz_dirs(&paths)?;
    cleanup_owned_goz_artifacts(&paths.project_dir)?;
    write_gob_variables(&paths.project_dir)?;
    cleanup_previous_import_artifacts(bridge_dir, &paths.project_dir)?;

    let mut object_list = String::new();
    let mut updated_objects: Vec<ImportedObjectMetadata> = previous_metadata
        .import_objects
        .iter()
        .filter(|item| item.stable_id != stable_id)
        .cloned()
        .collect();
    let mut result_items = String::new();
    let mut last_goz = String::new();

    for (index, mut item) in results.into_iter().enumerate() {
        plasticity_to_zbrush(&mut item.mesh, import_scale);
        let original_name = item.mesh.name.clone();
        let display_name = owned_goz_file_stem(
            item.stable_id,
            &sanitize_zbrush_subtool_name(&original_name),
        );
        item.mesh.name = display_name.clone();
        let base_path = paths.project_dir.join(&display_name);
        let goz_path = path_with_suffix(&base_path, ".GoZ");
        let ztn_path = path_with_suffix(&base_path, ".ztn");
        let goz_text = path_to_goz_text(&goz_path, false);

        atomic_write_goz(&goz_path, &item.mesh)?;
        atomic_write_text(&ztn_path, &path_to_goz_text(&base_path, false))?;
        object_list.push_str(&path_to_goz_text(&base_path, false));
        object_list.push('\n');
        last_goz = goz_text.clone();

        if index > 0 {
            result_items.push_str(",\n");
        }
        result_items.push_str(&format!(
            "    {{\"stable_id\": {}, \"version_id\": {}, \"name\": \"{}\", \"original_name\": \"{}\", \"goz_path\": \"{}\", \"vertices\": {}, \"faces\": {}}}",
            item.stable_id,
            item.version_id,
            escape_json(&display_name),
            escape_json(&original_name),
            escape_json(&goz_text),
            item.mesh.positions.len() / 3,
            item.mesh.sizes.len()
        ));
        updated_objects.push(ImportedObjectMetadata {
            stable_id: item.stable_id,
            version_id: item.version_id,
            name: display_name.clone(),
            original_name,
            goz_path: goz_text,
            import_order: previous_by_id
                .get(&item.stable_id)
                .map(|previous| previous.import_order)
                .unwrap_or(index),
            zbrush_subtool_id,
            import_scale,
        });
        append_log(
            bridge_dir,
            &format!(
                "active reimport wrote goz={} stable_id={} version_id={} vertices={} faces={}",
                last_goz,
                item.stable_id,
                item.version_id,
                item.mesh.positions.len() / 3,
                item.mesh.sizes.len()
            ),
        )?;
    }

    write_import_object_list(&paths.object_list_path, &object_list, 1)?;
    write_import_subtool_actions(bridge_dir, "delete_subtool_ids", &[zbrush_subtool_id])?;
    let plan = ImportIncrementalPlan {
        changed: vec![stable_id],
        ..ImportIncrementalPlan::default()
    };
    write_import_incremental_plan(bridge_dir, &plan)?;

    let mut metadata = previous_metadata;
    metadata.plasticity_filename = filename.clone();
    metadata.plasticity_stable_id = updated_objects
        .first()
        .map(|item| item.stable_id)
        .unwrap_or(0);
    metadata.plasticity_version_id = updated_objects
        .first()
        .map(|item| item.version_id)
        .unwrap_or(0);
    metadata.last_operation = "reimport_active_from_plasticity_native".to_owned();
    metadata.goz_application = APP_NAME.to_owned();
    metadata.goz_project_path = path_to_goz_text(&paths.project_dir, true);
    metadata.last_goz_object = last_goz.clone();
    metadata.import_objects = updated_objects;
    save_metadata(&metadata_path, &metadata)?;

    let elapsed_ms = start.elapsed().as_secs_f64() * 1000.0;
    let json = format!(
        "{{\n  \"ok\": true,\n  \"operation\": \"reimport_active_from_plasticity_native\",\n  \"elapsed_ms\": {:.3},\n  \"server\": \"{}\",\n  \"quality\": \"{}\",\n  \"scale\": {},\n  \"filename\": \"{}\",\n  \"object_list_path\": \"{}\",\n  \"stable_id\": {},\n  \"zbrush_subtool_id\": {},\n  \"import_count\": 1,\n  \"objects\": [\n{}\n  ]\n}}\n",
        elapsed_ms,
        escape_json(server),
        escape_json(quality),
        import_scale,
        escape_json(&filename),
        escape_json(&paths.object_list_path.to_string_lossy()),
        stable_id,
        zbrush_subtool_id,
        result_items
    );
    fs::write(
        bridge_dir
            .join("results")
            .join("reimport_active_from_plasticity_native.json"),
        json,
    )?;
    append_log(
        bridge_dir,
        &format!(
            "reimport_active_from_plasticity ok scale={} stable_id={} zbrush_subtool_id={} object_list={} elapsed_ms={:.3}",
            import_scale,
            stable_id,
            zbrush_subtool_id,
            paths.object_list_path.display(),
            elapsed_ms
        ),
    )?;
    Ok(1)
}

fn write_refacet_import_artifacts(
    bridge_dir: &Path,
    server: &str,
    target_ids: &[u32],
    results: Vec<ImportMeshResult>,
    active_subtool_id: u64,
    import_scale: f32,
    start: Instant,
) -> Result<usize, Box<dyn std::error::Error>> {
    let metadata_path = bridge_dir.join("bridge_metadata.json");
    let previous_metadata = load_metadata(&metadata_path)?;
    let previous_by_id: HashMap<u32, &ImportedObjectMetadata> = previous_metadata
        .import_objects
        .iter()
        .map(|item| (item.stable_id, item))
        .collect();
    let filename = results
        .first()
        .map(|item| item.filename.clone())
        .unwrap_or_else(|| previous_metadata.plasticity_filename.clone());
    let paths = default_goz_paths();
    ensure_goz_dirs(&paths)?;
    cleanup_owned_goz_artifacts(&paths.project_dir)?;
    write_gob_variables(&paths.project_dir)?;
    cleanup_previous_import_artifacts(bridge_dir, &paths.project_dir)?;

    let mut object_list = String::new();
    let mut updated_objects: Vec<ImportedObjectMetadata> = previous_metadata
        .import_objects
        .iter()
        .filter(|item| !target_ids.contains(&item.stable_id))
        .cloned()
        .collect();
    let mut result_items = String::new();
    let mut imported_target_ids = Vec::new();
    let mut last_goz = String::new();

    for (index, mut item) in results.into_iter().enumerate() {
        plasticity_to_zbrush(&mut item.mesh, import_scale);
        let original_name = item.mesh.name.clone();
        let display_name = owned_goz_file_stem(
            item.stable_id,
            &sanitize_zbrush_subtool_name(&original_name),
        );
        item.mesh.name = display_name.clone();
        let base_path = paths.project_dir.join(&display_name);
        let goz_path = path_with_suffix(&base_path, ".GoZ");
        let ztn_path = path_with_suffix(&base_path, ".ztn");
        let goz_text = path_to_goz_text(&goz_path, false);

        atomic_write_goz(&goz_path, &item.mesh)?;
        atomic_write_text(&ztn_path, &path_to_goz_text(&base_path, false))?;
        object_list.push_str(&path_to_goz_text(&base_path, false));
        object_list.push('\n');
        last_goz = goz_text.clone();
        imported_target_ids.push(item.stable_id);

        if index > 0 {
            result_items.push_str(",\n");
        }
        result_items.push_str(&format!(
            "    {{\"stable_id\": {}, \"version_id\": {}, \"name\": \"{}\", \"original_name\": \"{}\", \"goz_path\": \"{}\", \"vertices\": {}, \"faces\": {}}}",
            item.stable_id,
            item.version_id,
            escape_json(&display_name),
            escape_json(&original_name),
            escape_json(&goz_text),
            item.mesh.positions.len() / 3,
            item.mesh.sizes.len()
        ));
        updated_objects.push(ImportedObjectMetadata {
            stable_id: item.stable_id,
            version_id: item.version_id,
            name: display_name.clone(),
            original_name,
            goz_path: goz_text,
            import_order: previous_by_id
                .get(&item.stable_id)
                .map(|previous| previous.import_order)
                .unwrap_or(index),
            zbrush_subtool_id: previous_by_id
                .get(&item.stable_id)
                .map(|previous| previous.zbrush_subtool_id)
                .unwrap_or(0),
            import_scale,
        });
        append_log(
            bridge_dir,
            &format!(
                "refacet wrote goz={} stable_id={} version_id={} vertices={} faces={}",
                last_goz,
                item.stable_id,
                item.version_id,
                item.mesh.positions.len() / 3,
                item.mesh.sizes.len()
            ),
        )?;
    }

    let import_count = imported_target_ids.len();
    let delete_active_subtool =
        should_delete_refacet_active_subtool(active_subtool_id, import_count);
    if delete_active_subtool {
        if let Some(imported_id) = imported_target_ids.first() {
            if let Some(updated_object) = updated_objects
                .iter_mut()
                .find(|item| item.stable_id == *imported_id)
            {
                updated_object.zbrush_subtool_id = active_subtool_id;
            }
        }
    }
    write_import_object_list(&paths.object_list_path, &object_list, import_count)?;
    if delete_active_subtool {
        write_import_subtool_actions(bridge_dir, "delete_subtool_ids", &[active_subtool_id])?;
    } else {
        write_import_subtool_actions(bridge_dir, "delete_stable_ids", &imported_target_ids)?;
    }
    let plan = ImportIncrementalPlan {
        changed: imported_target_ids.clone(),
        ..ImportIncrementalPlan::default()
    };
    write_import_incremental_plan(bridge_dir, &plan)?;

    let mut metadata = previous_metadata;
    metadata.plasticity_filename = filename.clone();
    metadata.plasticity_stable_id = updated_objects
        .first()
        .map(|item| item.stable_id)
        .unwrap_or(0);
    metadata.plasticity_version_id = updated_objects
        .first()
        .map(|item| item.version_id)
        .unwrap_or(0);
    metadata.last_operation = "refacet_from_plasticity_native".to_owned();
    metadata.goz_application = APP_NAME.to_owned();
    metadata.goz_project_path = path_to_goz_text(&paths.project_dir, true);
    metadata.last_goz_object = last_goz.clone();
    metadata.import_objects = updated_objects;
    save_metadata(&metadata_path, &metadata)?;

    let elapsed_ms = start.elapsed().as_secs_f64() * 1000.0;
    let json = format!(
        "{{\n  \"ok\": true,\n  \"operation\": \"refacet_from_plasticity_native\",\n  \"elapsed_ms\": {:.3},\n  \"server\": \"{}\",\n  \"scale\": {},\n  \"filename\": \"{}\",\n  \"object_list_path\": \"{}\",\n  \"target_ids\": {:?},\n  \"import_count\": {},\n  \"objects\": [\n{}\n  ]\n}}\n",
        elapsed_ms,
        escape_json(server),
        import_scale,
        escape_json(&filename),
        escape_json(&paths.object_list_path.to_string_lossy()),
        imported_target_ids,
        import_count,
        result_items
    );
    fs::write(
        bridge_dir
            .join("results")
            .join("refacet_from_plasticity_native.json"),
        json,
    )?;
    append_log(
        bridge_dir,
        &format!(
            "refacet_from_plasticity ok scale={} import_count={} object_list={} elapsed_ms={:.3}",
            import_scale,
            import_count,
            paths.object_list_path.display(),
            elapsed_ms
        ),
    )?;
    Ok(import_count)
}

fn load_metadata(path: &Path) -> Result<BridgeMetadata, Box<dyn std::error::Error>> {
    if !path.exists() {
        return Ok(BridgeMetadata::default());
    }
    Ok(serde_json::from_str(&fs::read_to_string(path)?)?)
}

fn save_metadata(path: &Path, metadata: &BridgeMetadata) -> Result<(), Box<dyn std::error::Error>> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    fs::write(path, serde_json::to_string_pretty(metadata)? + "\n")?;
    Ok(())
}
fn is_different_plasticity_file(previous_filename: &str, current_filename: &str) -> bool {
    let previous = previous_filename.trim();
    let current = current_filename.trim();
    !previous.is_empty() && !current.is_empty() && previous != current
}
fn should_force_full_refresh(
    has_zbrush_plasticity_subtools: bool,
    previous_is_empty: bool,
    previous_signature: &str,
    current_signature: &str,
) -> bool {
    has_zbrush_plasticity_subtools
        && !previous_is_empty
        && previous_signature.trim() != current_signature.trim()
}

fn scene_subtool_ids_to_stable_ids(
    import_objects: &[ImportedObjectMetadata],
    scene_subtool_ids: &[u64],
) -> HashSet<u32> {
    let stable_id_by_subtool_id: HashMap<u64, u32> = import_objects
        .iter()
        .filter(|item| item.zbrush_subtool_id > 0)
        .map(|item| (item.zbrush_subtool_id, item.stable_id))
        .collect();
    scene_subtool_ids
        .iter()
        .filter_map(|subtool_id| stable_id_by_subtool_id.get(subtool_id).copied())
        .collect()
}

fn translate_scene_subtool_ids_for_import(
    previous_metadata: &BridgeMetadata,
    scene_subtool_ids: &[u64],
) -> (bool, HashSet<u32>) {
    let matched_stable_ids =
        scene_subtool_ids_to_stable_ids(&previous_metadata.import_objects, scene_subtool_ids);
    (!matched_stable_ids.is_empty(), matched_stable_ids)
}

fn format_stable_ids_for_log(stable_ids: &HashSet<u32>) -> String {
    let mut sorted = stable_ids.iter().copied().collect::<Vec<u32>>();
    sorted.sort_unstable();
    format!("{:?}", sorted)
}

fn same_import_scale(left: f32, right: f32) -> bool {
    (left - right).abs() <= f32::EPSILON * left.abs().max(right.abs()).max(1.0) * 4.0
}
fn build_import_incremental_plan(
    previous: &[ImportedObjectMetadata],
    current: &[ImportMeshResult],
    import_scale: f32,
) -> ImportIncrementalPlan {
    let previous_by_id: HashMap<u32, &ImportedObjectMetadata> =
        previous.iter().map(|item| (item.stable_id, item)).collect();
    let current_ids: HashSet<u32> = current.iter().map(|item| item.stable_id).collect();
    let mut plan = ImportIncrementalPlan::default();

    for item in current {
        match previous_by_id.get(&item.stable_id) {
            Some(previous_item)
                if previous_item.version_id == item.version_id
                    && same_import_scale(previous_item.import_scale, import_scale) =>
            {
                plan.unchanged.push(item.stable_id);
            }
            Some(_) => plan.changed.push(item.stable_id),
            None => plan.added.push(item.stable_id),
        }
    }

    for item in previous {
        if !current_ids.contains(&item.stable_id) {
            plan.deleted.push(item.stable_id);
        }
    }

    plan
}

fn write_import_incremental_plan(
    bridge_dir: &Path,
    plan: &ImportIncrementalPlan,
) -> Result<(), Box<dyn std::error::Error>> {
    let plan_path = bridge_dir
        .join("results")
        .join("import_incremental_plan.json");
    atomic_write_text(&plan_path, &(serde_json::to_string_pretty(plan)? + "\n"))?;
    Ok(())
}
fn resolve_incremental_delete_subtool_ids(
    delete_stable_ids: &[u32],
    previous_import_objects: &[ImportedObjectMetadata],
) -> Option<Vec<u64>> {
    let previous_by_id: HashMap<u32, &ImportedObjectMetadata> = previous_import_objects
        .iter()
        .map(|item| (item.stable_id, item))
        .collect();
    let mut subtool_ids = Vec::with_capacity(delete_stable_ids.len());

    for stable_id in delete_stable_ids {
        let zbrush_subtool_id = previous_by_id.get(stable_id)?.zbrush_subtool_id;
        if zbrush_subtool_id == 0 {
            return None;
        }
        subtool_ids.push(zbrush_subtool_id);
    }

    Some(subtool_ids)
}

fn write_incremental_import_subtool_actions(
    bridge_dir: &Path,
    delete_stable_ids: &[u32],
    previous_import_objects: &[ImportedObjectMetadata],
) -> Result<(), Box<dyn std::error::Error>> {
    if delete_stable_ids.is_empty() {
        append_log(
            bridge_dir,
            "import incremental delete actions mode=none stable_ids=[]",
        )?;
        return write_import_subtool_actions(bridge_dir, "none", &[] as &[u32]);
    }

    if let Some(subtool_ids) =
        resolve_incremental_delete_subtool_ids(delete_stable_ids, previous_import_objects)
    {
        append_log(
            bridge_dir,
            &format!(
                "import incremental delete actions mode=delete_subtool_ids stable_ids={:?} subtool_ids={:?}",
                delete_stable_ids, subtool_ids
            ),
        )?;
        write_import_subtool_actions(bridge_dir, "delete_subtool_ids", &subtool_ids)
    } else {
        append_log(
            bridge_dir,
            &format!(
                "import incremental delete actions mode=delete_stable_ids fallback stable_ids={:?}",
                delete_stable_ids
            ),
        )?;
        write_import_subtool_actions(bridge_dir, "delete_stable_ids", delete_stable_ids)
    }
}
fn resolve_force_replace_delete_subtool_ids(
    previous_import_objects: &[ImportedObjectMetadata],
) -> Option<Vec<u64>> {
    if previous_import_objects.is_empty() {
        return None;
    }

    let mut subtool_ids = Vec::with_capacity(previous_import_objects.len());
    for previous in previous_import_objects {
        if previous.zbrush_subtool_id == 0 {
            return None;
        }
        subtool_ids.push(previous.zbrush_subtool_id);
    }

    Some(subtool_ids)
}

fn write_force_replace_import_subtool_actions(
    bridge_dir: &Path,
    previous_import_objects: &[ImportedObjectMetadata],
) -> Result<(), Box<dyn std::error::Error>> {
    if let Some(subtool_ids) = resolve_force_replace_delete_subtool_ids(previous_import_objects) {
        append_log(
            bridge_dir,
            &format!(
                "import force-replace delete actions mode=delete_subtool_ids previous_count={} subtool_ids={:?}",
                previous_import_objects.len(),
                subtool_ids
            ),
        )?;
        write_import_subtool_actions(bridge_dir, "delete_subtool_ids", &subtool_ids)
    } else {
        append_log(
            bridge_dir,
            &format!(
                "import force-replace delete actions mode=delete_old_plasticity fallback previous_count={}",
                previous_import_objects.len()
            ),
        )?;
        write_import_subtool_actions(bridge_dir, "delete_old_plasticity", &[] as &[u64])
    }
}

fn write_import_object_list(
    object_list_path: &Path,
    object_list: &str,
    import_count: usize,
) -> Result<(), Box<dyn std::error::Error>> {
    if import_count > 0 {
        atomic_write_text(object_list_path, object_list)?;
        require_nonempty(object_list_path)?;
    } else {
        remove_file_if_exists(object_list_path)?;
    }
    Ok(())
}

fn should_delete_refacet_active_subtool(active_subtool_id: u64, import_count: usize) -> bool {
    active_subtool_id > 0 && import_count == 1
}

fn write_import_subtool_actions<T: std::fmt::Display>(
    bridge_dir: &Path,
    mode: &str,
    delete_stable_ids: &[T],
) -> Result<(), Box<dyn std::error::Error>> {
    let mut text = String::new();
    text.push_str(mode);
    text.push('\n');
    for stable_id in delete_stable_ids {
        text.push_str(&stable_id.to_string());
        text.push('\n');
    }
    let action_path = bridge_dir
        .join("results")
        .join("import_subtool_actions.txt");
    atomic_write_text(&action_path, &text)?;
    Ok(())
}

fn ensure_bridge_dir(ptr: *const c_char) -> Result<(), Box<dyn std::error::Error>> {
    let bridge_dir = read_c_string(ptr)
        .map(|value| value.trim().to_owned())
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .ok_or("Missing bridge dir")?;
    fs::create_dir_all(&bridge_dir)?;
    fs::create_dir_all(bridge_dir.join("commands"))?;
    fs::create_dir_all(bridge_dir.join("results"))?;
    Ok(())
}

fn trace_from_zscript(ptr: *const c_char) -> Result<(), Box<dyn std::error::Error>> {
    let raw = read_c_string(ptr).unwrap_or_default();
    let mut parts = raw.splitn(2, '|');
    let bridge_dir = parts
        .next()
        .map(|value| value.trim())
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .unwrap_or_else(default_bridge_dir);
    let message = parts.next().unwrap_or("").trim();
    append_log(&bridge_dir, &format!("zscript_trace {}", message))?;
    Ok(())
}

fn record_imported_subtool(ptr: *const c_char) -> Result<(), Box<dyn std::error::Error>> {
    let (bridge_dir, stable_id, zbrush_subtool_id) = parse_record_imported_subtool_input(ptr);
    if stable_id == 0 || zbrush_subtool_id == 0 {
        return Err(format!(
            "Invalid imported SubTool record stable_id={} zbrush_subtool_id={}",
            stable_id, zbrush_subtool_id
        )
        .into());
    }
    let metadata_path = bridge_dir.join("bridge_metadata.json");
    let mut metadata = load_metadata(&metadata_path)?;
    let Some(item) = metadata
        .import_objects
        .iter_mut()
        .find(|item| item.stable_id == stable_id)
    else {
        return Err(format!("Imported stable_id={} is missing from metadata", stable_id).into());
    };
    item.zbrush_subtool_id = zbrush_subtool_id;
    save_metadata(&metadata_path, &metadata)?;
    append_log(
        &bridge_dir,
        &format!(
            "recorded imported subtool stable_id={} zbrush_subtool_id={}",
            stable_id, zbrush_subtool_id
        ),
    )?;
    Ok(())
}

fn send_message(
    socket: &mut PlasticitySocket,
    message_type: u32,
    payload: &[u8],
    message_id: &mut u32,
) -> Result<(), Box<dyn std::error::Error>> {
    *message_id += 1;
    let mut msg = Vec::with_capacity(8 + payload.len());
    push_u32(&mut msg, message_type);
    push_u32(&mut msg, *message_id);
    msg.extend_from_slice(payload);
    socket.send(Message::Binary(msg))?;
    Ok(())
}

fn recv_binary(socket: &mut PlasticitySocket) -> Result<Vec<u8>, Box<dyn std::error::Error>> {
    match socket.read()? {
        Message::Binary(bytes) => Ok(bytes),
        other => Err(format!("Expected binary Plasticity response, got {:?}", other).into()),
    }
}

fn read_header(message: &[u8]) -> Result<(u32, u32, usize), Box<dyn std::error::Error>> {
    if message.len() < 8 {
        return Err("Plasticity response too short".into());
    }
    Ok((
        u32::from_le_bytes(message[0..4].try_into()?),
        u32::from_le_bytes(message[4..8].try_into()?),
        8,
    ))
}

fn read_u32(message: &[u8], offset: &mut usize) -> Result<u32, Box<dyn std::error::Error>> {
    if *offset + 4 > message.len() {
        return Err("Unexpected end of Plasticity response while reading u32".into());
    }
    let value = u32::from_le_bytes(message[*offset..*offset + 4].try_into()?);
    *offset += 4;
    Ok(value)
}

fn read_i32(message: &[u8], offset: &mut usize) -> Result<i32, Box<dyn std::error::Error>> {
    if *offset + 4 > message.len() {
        return Err("Unexpected end of Plasticity response while reading i32".into());
    }
    let value = i32::from_le_bytes(message[*offset..*offset + 4].try_into()?);
    *offset += 4;
    Ok(value)
}

fn read_str(message: &[u8], offset: &mut usize) -> Result<String, Box<dyn std::error::Error>> {
    let length = read_u32(message, offset)? as usize;
    if *offset + length > message.len() {
        return Err("Unexpected end of Plasticity response while reading string".into());
    }
    let raw = &message[*offset..*offset + length];
    let padding = (4 - (length % 4)) % 4;
    if *offset + length + padding > message.len() {
        return Err("Unexpected end of Plasticity response while reading string padding".into());
    }
    *offset += length + padding;
    Ok(String::from_utf8(raw.to_vec())?)
}

fn read_i32_array(
    message: &[u8],
    offset: &mut usize,
) -> Result<Vec<i32>, Box<dyn std::error::Error>> {
    let count = read_u32(message, offset)? as usize;
    if *offset + count * 4 > message.len() {
        return Err("Unexpected end of Plasticity response while reading i32 array".into());
    }
    let mut values = Vec::with_capacity(count);
    for _ in 0..count {
        values.push(read_i32(message, offset)?);
    }
    Ok(values)
}

fn read_f32_array(
    message: &[u8],
    offset: &mut usize,
) -> Result<Vec<f32>, Box<dyn std::error::Error>> {
    let count = read_u32(message, offset)? as usize;
    if *offset + count * 4 > message.len() {
        return Err("Unexpected end of Plasticity response while reading f32 array".into());
    }
    let mut values = Vec::with_capacity(count);
    for _ in 0..count {
        values.push(f32::from_le_bytes(
            message[*offset..*offset + 4].try_into()?,
        ));
        *offset += 4;
    }
    Ok(values)
}

fn skip_f32_array(message: &[u8], offset: &mut usize) -> Result<(), Box<dyn std::error::Error>> {
    let count = read_u32(message, offset)? as usize;
    skip_bytes(message, offset, count * 4)
}

fn skip_i32_array(message: &[u8], offset: &mut usize) -> Result<(), Box<dyn std::error::Error>> {
    let count = read_u32(message, offset)? as usize;
    skip_bytes(message, offset, count * 4)
}

fn skip_f32_triplets(message: &[u8], offset: &mut usize) -> Result<(), Box<dyn std::error::Error>> {
    let count = read_u32(message, offset)? as usize;
    skip_bytes(message, offset, count * 3 * 4)
}

fn skip_i32_triplets(message: &[u8], offset: &mut usize) -> Result<(), Box<dyn std::error::Error>> {
    let count = read_u32(message, offset)? as usize;
    skip_bytes(message, offset, count * 3 * 4)
}

fn skip_bytes(
    message: &[u8],
    offset: &mut usize,
    count: usize,
) -> Result<(), Box<dyn std::error::Error>> {
    if *offset + count > message.len() {
        return Err("Unexpected end of Plasticity response while skipping payload".into());
    }
    *offset += count;
    Ok(())
}

fn push_u32(buffer: &mut Vec<u8>, value: u32) {
    buffer.extend_from_slice(&value.to_le_bytes());
}
fn push_f32(buffer: &mut Vec<u8>, value: f32) {
    buffer.extend_from_slice(&value.to_le_bytes());
}

fn push_str(buffer: &mut Vec<u8>, value: &str) {
    let raw = value.as_bytes();
    push_u32(buffer, raw.len() as u32);
    buffer.extend_from_slice(raw);
    let padding = (4 - (raw.len() % 4)) % 4;
    buffer.extend(std::iter::repeat(0).take(padding));
}
fn sizes_from_face_facets(
    face_facets: &[i32],
    index_count: usize,
) -> Result<Vec<u32>, Box<dyn std::error::Error>> {
    if face_facets.is_empty() {
        if index_count % 3 != 0 {
            return Err(format!(
                "Triangulated refacet index count is not divisible by 3: {}",
                index_count
            )
            .into());
        }
        return Ok(vec![3; index_count / 3]);
    }
    let mut sizes = Vec::new();
    let mut start = 0_usize;
    for i in 1..face_facets.len() {
        if face_facets[i] != face_facets[i - 1] {
            sizes.push((i - start) as u32);
            start = i;
        }
    }
    sizes.push((face_facets.len() - start) as u32);
    let sum: u32 = sizes.iter().sum();
    if sum as usize != index_count {
        return Err(format!(
            "Refacet face metadata length {} does not match index count {}",
            sum, index_count
        )
        .into());
    }
    Ok(sizes)
}

fn parse_import_scale(optional_number_input: c_double) -> Result<f32, Box<dyn std::error::Error>> {
    let scale = optional_number_input as f32;
    if !scale.is_finite() {
        return Err(format!("Import scale must be finite; got {}", optional_number_input).into());
    }
    if optional_number_input == 0.0 {
        return Ok(1.0);
    }
    IMPORT_SCALE_LEVELS
        .iter()
        .copied()
        .find(|allowed| (scale - allowed).abs() <= f32::EPSILON * allowed.abs().max(1.0) * 4.0)
        .ok_or_else(|| {
            format!(
                "Import scale must be one of 0.1, 1, 10, or 100; got {}",
                optional_number_input
            )
            .into()
        })
}
fn parse_import_input(
    ptr: *const c_char,
) -> (
    PathBuf,
    String,
    String,
    bool,
    Option<HashSet<u32>>,
    Option<Vec<u64>>,
) {
    let raw = read_c_string(ptr).unwrap_or_default();
    let parts: Vec<&str> = raw.split('|').collect();
    let bridge_dir = parts
        .get(0)
        .map(|value| value.trim())
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .unwrap_or_else(default_bridge_dir);
    let server = parts
        .get(1)
        .map(|value| value.trim())
        .filter(|value| !value.is_empty())
        .unwrap_or("localhost:8980")
        .to_owned();
    let quality = parts
        .get(2)
        .map(|value| value.trim())
        .filter(|value| !value.is_empty())
        .unwrap_or("medium")
        .to_owned();
    let has_zbrush_plasticity_subtools = parts
        .get(3)
        .map(|value| value.trim() == "1")
        .unwrap_or(true);
    let zbrush_stable_ids = parse_u32_set_part(&parts, 4);
    let scene_subtool_ids = parse_u64_list_part(&parts, 5);
    (
        bridge_dir,
        server,
        quality,
        has_zbrush_plasticity_subtools,
        zbrush_stable_ids,
        scene_subtool_ids,
    )
}

fn parse_import_auto_refacet_input(ptr: *const c_char) -> ImportFromPlasticityRequest {
    let raw = read_c_string(ptr).unwrap_or_default();
    let parts: Vec<&str> = raw.split('|').collect();
    let (bridge_dir, server, stable_ids, options, _, scene_subtool_ids) = parse_refacet_input(ptr);
    let zbrush_stable_ids = if stable_ids.is_empty() {
        None
    } else {
        Some(stable_ids.into_iter().collect::<HashSet<u32>>())
    };

    ImportFromPlasticityRequest {
        bridge_dir,
        server,
        quality: "auto_refacet".to_owned(),
        has_zbrush_plasticity_subtools: parse_bool_part(&parts, 16, true),
        zbrush_stable_ids,
        scene_subtool_ids,
        options,
        auto_refacet: true,
        import_scale: 1.0,
    }
}

fn parse_reimport_active_input(ptr: *const c_char) -> (PathBuf, String, String, u32, u64) {
    let raw = read_c_string(ptr).unwrap_or_default();
    let parts: Vec<&str> = raw.split('|').collect();
    let bridge_dir = parts
        .get(0)
        .map(|value| value.trim())
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .unwrap_or_else(default_bridge_dir);
    let server = parts
        .get(1)
        .map(|value| value.trim())
        .filter(|value| !value.is_empty())
        .unwrap_or("localhost:8980")
        .to_owned();
    let quality = parts
        .get(2)
        .map(|value| value.trim())
        .filter(|value| !value.is_empty())
        .unwrap_or("normal")
        .to_owned();
    let stable_id = parts
        .get(3)
        .and_then(|value| value.trim().parse::<u32>().ok())
        .unwrap_or(0);
    let zbrush_subtool_id = parts
        .get(4)
        .and_then(|value| value.trim().parse::<u64>().ok())
        .unwrap_or(0);
    (bridge_dir, server, quality, stable_id, zbrush_subtool_id)
}

fn parse_refacet_input(
    ptr: *const c_char,
) -> (
    PathBuf,
    String,
    Vec<u32>,
    RefacetOptions,
    u64,
    Option<Vec<u64>>,
) {
    let raw = read_c_string(ptr).unwrap_or_default();
    let parts: Vec<&str> = raw.split('|').collect();
    let bridge_dir = parts
        .get(0)
        .map(|value| value.trim())
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .unwrap_or_else(default_bridge_dir);
    let server = parts
        .get(1)
        .map(|value| value.trim())
        .filter(|value| !value.is_empty())
        .unwrap_or("localhost:8980")
        .to_owned();
    let stable_ids = parts
        .get(2)
        .map(|value| {
            value
                .split(',')
                .filter_map(|id| id.trim().parse::<u32>().ok())
                .filter(|id| *id > 0)
                .collect::<Vec<u32>>()
        })
        .unwrap_or_default();
    let mut options = RefacetOptions::default();
    options.max_sides = parse_u32_part(&parts, 3, options.max_sides);
    options.relative_to_bbox = parse_bool_part(&parts, 4, options.relative_to_bbox);
    options.curve_chord_tolerance = parse_f32_part(&parts, 5, options.curve_chord_tolerance);
    options.curve_chord_angle = parse_f32_part(&parts, 6, options.curve_chord_angle);
    options.surface_plane_tolerance = parse_f32_part(&parts, 7, options.surface_plane_tolerance);
    options.surface_plane_angle = parse_f32_part(&parts, 8, options.surface_plane_angle);
    options.match_topology = parse_bool_part(&parts, 9, options.match_topology);
    options.plane_angle = parse_f32_part(&parts, 10, options.plane_angle);
    options.min_width = parse_f32_part(&parts, 11, options.min_width);
    options.max_width = parse_f32_part(&parts, 12, options.max_width);
    options.curve_chord_max = parse_f32_part(&parts, 13, options.curve_chord_max);
    options.shape = parse_u32_part(&parts, 14, options.shape);
    let active_subtool_id = parse_u64_part(&parts, 15, 0);
    let scene_subtool_ids = parse_u64_list_part(&parts, 17);
    (
        bridge_dir,
        server,
        stable_ids,
        options,
        active_subtool_id,
        scene_subtool_ids,
    )
}

fn parse_u32_set_part(parts: &[&str], index: usize) -> Option<HashSet<u32>> {
    parts.get(index).map(|value| {
        value
            .split(',')
            .filter_map(|id| id.trim().parse::<u32>().ok())
            .collect::<HashSet<u32>>()
    })
}

fn parse_u64_list_part(parts: &[&str], index: usize) -> Option<Vec<u64>> {
    parts.get(index).map(|value| {
        value
            .split(',')
            .filter_map(|id| id.trim().parse::<u64>().ok())
            .filter(|id| *id > 0)
            .collect::<Vec<u64>>()
    })
}

fn parse_f32_part(parts: &[&str], index: usize, default: f32) -> f32 {
    parts
        .get(index)
        .and_then(|value| value.trim().parse::<f32>().ok())
        .unwrap_or(default)
}

fn parse_u32_part(parts: &[&str], index: usize, default: u32) -> u32 {
    parts
        .get(index)
        .and_then(|value| value.trim().parse::<u32>().ok())
        .unwrap_or(default)
}

fn parse_u64_part(parts: &[&str], index: usize, default: u64) -> u64 {
    parts
        .get(index)
        .and_then(|value| value.trim().parse::<u64>().ok())
        .unwrap_or(default)
}

fn parse_bool_part(parts: &[&str], index: usize, default: bool) -> bool {
    parts
        .get(index)
        .map(|value| matches!(value.trim(), "1" | "true" | "TRUE" | "True"))
        .unwrap_or(default)
}

fn refacet_options_json(options: &RefacetOptions) -> String {
    format!(
        "{{\"relative_to_bbox\":{},\"curve_chord_tolerance\":{},\"curve_chord_angle\":{},\"surface_plane_tolerance\":{},\"surface_plane_angle\":{},\"match_topology\":{},\"max_sides\":{},\"plane_angle\":{},\"min_width\":{},\"max_width\":{},\"curve_chord_max\":{},\"shape\":{}}}",
        options.relative_to_bbox,
        options.curve_chord_tolerance,
        options.curve_chord_angle,
        options.surface_plane_tolerance,
        options.surface_plane_angle,
        options.match_topology,
        options.max_sides,
        options.plane_angle,
        options.min_width,
        options.max_width,
        options.curve_chord_max,
        options.shape
    )
}

fn quality_tolerance(quality: &str) -> f32 {
    match quality {
        "low" => 0.05,
        "high" => 0.002,
        "ultra" => 0.0005,
        "extreme" => 0.0001,
        _ => 0.01,
    }
}

fn quality_refacet_options(quality: &str) -> RefacetOptions {
    let tolerance = quality_tolerance(quality);
    RefacetOptions {
        curve_chord_tolerance: tolerance,
        surface_plane_tolerance: tolerance,
        ..RefacetOptions::default()
    }
}
fn parse_record_imported_subtool_input(ptr: *const c_char) -> (PathBuf, u32, u64) {
    let raw = read_c_string(ptr).unwrap_or_default();
    let parts: Vec<&str> = raw.split('|').collect();
    let bridge_dir = parts
        .get(0)
        .map(|value| value.trim())
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .unwrap_or_else(default_bridge_dir);
    let stable_id = parts
        .get(1)
        .and_then(|value| value.trim().parse::<u32>().ok())
        .unwrap_or(0);
    let zbrush_subtool_id = parts
        .get(2)
        .and_then(|value| value.trim().parse::<u64>().ok())
        .unwrap_or(0);
    (bridge_dir, stable_id, zbrush_subtool_id)
}

fn parse_clear_refacet_state_input(ptr: *const c_char) -> (PathBuf, Option<PathBuf>) {
    let raw = read_c_string(ptr).unwrap_or_default();
    let parts: Vec<&str> = raw.split('|').collect();
    let bridge_dir = parts
        .get(0)
        .map(|value| value.trim())
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .unwrap_or_else(default_bridge_dir);
    let legacy_state = parts
        .get(1)
        .map(|value| value.trim())
        .filter(|value| !value.is_empty())
        .map(PathBuf::from);
    (bridge_dir, legacy_state)
}

fn clear_refacet_state(ptr: *const c_char) -> std::io::Result<usize> {
    let (bridge_dir, legacy_state) = parse_clear_refacet_state_input(ptr);
    let mut deleted = 0usize;
    for path in [
        bridge_dir.join("refacet_state.zvr"),
        bridge_dir.join("refacet_state_v2.zvr"),
        bridge_dir.join("refacet_state_version.zvr"),
    ] {
        if path.exists() {
            fs::remove_file(&path)?;
            deleted += 1;
        }
    }
    if let Some(path) = legacy_state {
        if path.exists() {
            fs::remove_file(&path)?;
            deleted += 1;
        }
    }
    append_log(
        &bridge_dir,
        &format!("clear_refacet_state deleted={}", deleted),
    )?;
    Ok(deleted)
}

fn parse_send_input(ptr: *const c_char) -> (PathBuf, String) {
    let raw = read_c_string(ptr).unwrap_or_default();
    if let Some((bridge, server)) = raw.split_once('|') {
        let bridge_dir = if bridge.trim().is_empty() {
            default_bridge_dir()
        } else {
            PathBuf::from(bridge.trim())
        };
        let server = if server.trim().is_empty() {
            "localhost:8980".to_owned()
        } else {
            server.trim().to_owned()
        };
        (bridge_dir, server)
    } else {
        let bridge_dir = if raw.trim().is_empty() {
            default_bridge_dir()
        } else {
            PathBuf::from(raw.trim())
        };
        (bridge_dir, "localhost:8980".to_owned())
    }
}

struct GoZPaths {
    gozbrush_dir: PathBuf,
    project_dir: PathBuf,
    object_list_path: PathBuf,
}

fn default_goz_paths() -> GoZPaths {
    let public = std::env::var_os("PUBLIC")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from(r"C:\Users\Public"));
    let pixologic = public.join("Pixologic");
    let gozbrush_dir = pixologic.join("GoZBrush");
    let project_dir = pixologic.join("GoZProjects").join("Default");
    let object_list_path = gozbrush_dir.join("GoZ_ObjectList.txt");
    GoZPaths {
        gozbrush_dir,
        project_dir,
        object_list_path,
    }
}

fn ensure_goz_dirs(paths: &GoZPaths) -> std::io::Result<()> {
    fs::create_dir_all(&paths.gozbrush_dir)?;
    fs::create_dir_all(&paths.project_dir)?;
    Ok(())
}

fn cleanup_owned_goz_artifacts(project_dir: &Path) -> std::io::Result<()> {
    if !project_dir.exists() {
        return Ok(());
    }
    for entry in fs::read_dir(project_dir)? {
        let path = entry?.path();
        let Some(name) = path.file_name().and_then(|value| value.to_str()) else {
            continue;
        };
        if name.starts_with(OWNED_OBJECT_PREFIX)
            && (name.ends_with(".GoZ")
                || name.ends_with(".ztn")
                || name.ends_with(".GoZ.tmp")
                || name.ends_with(".ztn.tmp"))
        {
            fs::remove_file(path)?;
        }
    }
    Ok(())
}

fn cleanup_previous_import_artifacts(
    bridge_dir: &Path,
    project_dir: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    let metadata_path = bridge_dir.join("bridge_metadata.json");
    let metadata = load_metadata(&metadata_path).map_err(|error| {
        format!(
            "Failed to load previous import metadata {}: {}",
            metadata_path.display(),
            error
        )
    })?;
    for item in metadata.import_objects {
        if item.goz_path.trim().is_empty() {
            continue;
        }
        let goz_path = PathBuf::from(item.goz_path.replace('/', "\\"));
        if !is_path_inside_dir(&goz_path, project_dir) {
            continue;
        }
        remove_file_if_exists(&goz_path)?;
        remove_file_if_exists(&goz_path.with_extension("ztn"))?;
    }
    Ok(())
}

fn is_path_inside_dir(path: &Path, dir: &Path) -> bool {
    let Some(parent) = path.parent() else {
        return false;
    };
    normalize_path_text(parent) == normalize_path_text(dir)
}

fn normalize_path_text(path: &Path) -> String {
    path.to_string_lossy()
        .replace('\\', "/")
        .to_ascii_lowercase()
}

fn remove_file_if_exists(path: &Path) -> std::io::Result<()> {
    match fs::remove_file(path) {
        Ok(()) => Ok(()),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error),
    }
}

fn write_gob_variables(project_dir: &Path) -> Result<(), Box<dyn std::error::Error>> {
    let values = vec![
        ".GoZ".to_owned(),
        ".bmp".to_owned(),
        "_diff".to_owned(),
        "_norm".to_owned(),
        "_disp".to_owned(),
        "PlasticityZBrushBridge 1.2.0".to_owned(),
        path_to_goz_text(project_dir, true),
    ];
    let mut payload = vec![0xE9, 0x03, 0x00, 0x00, values.len() as u8, 0x00, 0x00];
    for value in values {
        payload.push(0x00);
        payload.push(0x53);
        payload.extend_from_slice(value.as_bytes());
    }
    payload.push(0x00);
    atomic_write_bytes(&project_dir.join("GoB_variables.zvr"), &payload)?;
    Ok(())
}

fn atomic_write_goz(path: &Path, mesh: &MeshData) -> Result<(), Box<dyn std::error::Error>> {
    let tmp = path_with_suffix(path, ".tmp");
    write_goz(&tmp, mesh)?;
    replace_file(&tmp, path)?;
    Ok(())
}

fn atomic_write_text(path: &Path, text: &str) -> std::io::Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let tmp = path_with_suffix(path, ".tmp");
    fs::write(&tmp, text)?;
    replace_file(&tmp, path)
}

fn atomic_write_bytes(path: &Path, payload: &[u8]) -> std::io::Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let tmp = path_with_suffix(path, ".tmp");
    fs::write(&tmp, payload)?;
    replace_file(&tmp, path)
}

fn replace_file(tmp: &Path, target: &Path) -> std::io::Result<()> {
    if target.exists() {
        fs::remove_file(target)?;
    }
    fs::rename(tmp, target)
}

fn require_nonempty(path: &Path) -> Result<(), Box<dyn std::error::Error>> {
    let metadata = fs::metadata(path)?;
    if metadata.len() == 0 {
        return Err(format!("Expected non-empty file: {}", path.display()).into());
    }
    Ok(())
}

fn path_with_suffix(path: &Path, suffix: &str) -> PathBuf {
    PathBuf::from(format!("{}{}", path.display(), suffix))
}

fn path_to_goz_text(path: &Path, trailing_slash: bool) -> String {
    let mut text = path.to_string_lossy().replace('\\', "/");
    if trailing_slash && !text.ends_with('/') {
        text.push('/');
    }
    text
}

fn sanitize_zbrush_subtool_name(name: &str) -> String {
    let mut cleaned = String::new();
    for ch in name.chars() {
        if matches!(
            ch,
            '<' | '>' | ':' | '"' | '/' | '\\' | '|' | '?' | '*' | '.'
        ) || ch.is_control()
        {
            cleaned.push('_');
        } else {
            cleaned.push(ch);
        }
    }
    let cleaned = cleaned.trim_matches(|ch| ch == ' ' || ch == '.' || ch == '_');
    if cleaned.is_empty() {
        "mesh".to_owned()
    } else {
        cleaned.to_owned()
    }
}

fn owned_goz_file_stem(stable_id: u32, display_name: &str) -> String {
    format!(
        "{}{}_{}",
        OWNED_OBJECT_PREFIX,
        stable_id,
        sanitize_zbrush_subtool_name(display_name)
    )
}

#[cfg(test)]
mod tests {
    use super::{
        build_import_incremental_plan, clear_refacet_state, import_failure_kind,
        import_failure_user_message, is_different_plasticity_file, is_plasticity_connection_error,
        is_websocket_size_limit_error, last_failure_message_text, owned_goz_file_stem,
        parse_import_input, parse_import_scale, parse_refacet_input, plasticity_to_zbrush,
        plasticity_websocket_config, refacet_failure_user_message, sanitize_zbrush_subtool_name,
        should_delete_refacet_active_subtool, should_force_full_refresh,
        translate_scene_subtool_ids_for_import, write_force_replace_import_subtool_actions,
        write_import_object_list, write_import_subtool_actions,
        write_incremental_import_subtool_actions, BridgeMetadata, ImportMeshResult,
        ImportedObjectMetadata, MeshData, RefacetOptions, PLASTICITY_WS_MAX_FRAME_SIZE,
        PLASTICITY_WS_MAX_MESSAGE_SIZE,
    };

    #[test]
    fn import_scale_accepts_levels_and_zero_compatibility() {
        assert_eq!(parse_import_scale(0.0).unwrap(), 1.0);
        assert_eq!(parse_import_scale(0.1).unwrap(), 0.1);
        assert_eq!(parse_import_scale(1.0).unwrap(), 1.0);
        assert_eq!(parse_import_scale(10.0).unwrap(), 10.0);
        assert_eq!(parse_import_scale(100.0).unwrap(), 100.0);
        assert!(parse_import_scale(2.0).is_err());
        assert!(parse_import_scale(f64::NAN).is_err());
    }

    #[test]
    fn plasticity_to_zbrush_applies_import_scale_about_world_origin() {
        let mut mesh = MeshData {
            name: "Mesh".to_owned(),
            positions: vec![1.0, 2.0, 3.0, -4.0, 5.0, -6.0],
            indices: Vec::new(),
            sizes: Vec::new(),
        };

        plasticity_to_zbrush(&mut mesh, 10.0);

        assert_eq!(mesh.positions, vec![10.0, -30.0, 20.0, -40.0, 60.0, 50.0]);
    }
    #[test]
    fn zbrush_display_name_replaces_dot_suffixes() {
        assert_eq!(sanitize_zbrush_subtool_name("Extruded.002"), "Extruded_002");
        assert_eq!(sanitize_zbrush_subtool_name("..."), "mesh");
    }

    #[test]
    fn goz_file_stem_uses_stable_id_to_preserve_duplicate_identity() {
        let display_name = sanitize_zbrush_subtool_name("Extruded.002");
        assert_eq!(display_name, "Extruded_002");
        assert_eq!(
            owned_goz_file_stem(28, &display_name),
            "PZB_28_Extruded_002"
        );
    }
    #[test]
    fn plasticity_filename_change_requires_known_different_names() {
        assert!(is_different_plasticity_file("ModelA", "ModelB"));
        assert!(!is_different_plasticity_file("", "ModelB"));
        assert!(!is_different_plasticity_file("ModelA", ""));
        assert!(!is_different_plasticity_file("ModelA", "ModelA"));
    }
    #[test]
    fn plasticity_websocket_config_allows_one_gib_refacet_frames() {
        let config = plasticity_websocket_config();
        assert_eq!(PLASTICITY_WS_MAX_FRAME_SIZE, 1024 << 20);
        assert_eq!(PLASTICITY_WS_MAX_MESSAGE_SIZE, 1024 << 20);
        assert_eq!(config.max_frame_size, Some(PLASTICITY_WS_MAX_FRAME_SIZE));
        assert_eq!(
            config.max_message_size,
            Some(PLASTICITY_WS_MAX_MESSAGE_SIZE)
        );
    }

    #[test]
    fn refacet_size_limit_error_gets_actionable_message() {
        let error = "Space limit exceeded: Message too long: 300000000 > 268435456";
        assert!(is_websocket_size_limit_error(error));
        let user_message = refacet_failure_user_message(error);
        assert!(user_message.contains("Plasticity returned a mesh response larger"));
        assert!(user_message.contains("Lower Refacet precision"));
    }
    #[test]
    fn last_failure_message_starts_with_exact_technical_error() {
        let error = "Space limit exceeded: Message too long: 192162524 > 134217728";
        let text = last_failure_message_text(
            "refacet_from_plasticity_native",
            error,
            &refacet_failure_user_message(error),
            "Lower Refacet precision.",
        );
        assert!(text.starts_with(error));
        assert!(text.contains("Operation: refacet_from_plasticity_native"));
    }

    #[test]
    fn plasticity_connection_errors_are_classified_for_zscript() {
        assert!(is_plasticity_connection_error(
            "IO error: Connection refused (os error 10061)"
        ));
        assert!(is_plasticity_connection_error(
            "Tcp connect error: No connection could be made because the target machine actively refused it."
        ));
        assert!(is_plasticity_connection_error(
            "URL error: Unable to connect to ws://localhost:8980/"
        ));
        assert!(is_plasticity_connection_error(
            "IO error: connection timed out (os error 10060)"
        ));
        assert!(!is_plasticity_connection_error(
            "Plasticity returned no visible or available mesh objects"
        ));
    }
    #[test]
    fn import_failures_are_classified_for_zscript() {
        assert_eq!(
            import_failure_kind("Plasticity returned no visible or available mesh objects"),
            "no_mesh"
        );
        assert_eq!(
            import_failure_kind(
                "IO error: An existing connection was forcibly closed by the remote host. (os error 10054)"
            ),
            "plasticity_api"
        );
        assert_eq!(
            import_failure_kind("URL error: Unable to connect to ws://localhost:8980/"),
            "connection"
        );
        assert!(import_failure_user_message(
            "Plasticity returned no visible or available mesh objects"
        )
        .contains("Plasticity is connected"));
    }

    #[test]
    fn parse_refacet_input_matches_blender_gamedev_order() {
        let raw = std::ffi::CString::new(
            "C:/Bridge|localhost:8980|56,58|4|1|0.02|0.45|0.03|0.55|0|0.1|0.2|1.5|0.8|20502",
        )
        .unwrap();

        let (bridge_dir, server, ids, options, active_subtool_id, scene_subtool_ids) =
            parse_refacet_input(raw.as_ptr());

        assert_eq!(bridge_dir, std::path::PathBuf::from("C:/Bridge"));
        assert_eq!(server, "localhost:8980");
        assert_eq!(ids, vec![56, 58]);
        assert_eq!(options.max_sides, 4);
        assert!(options.relative_to_bbox);
        assert_eq!(options.curve_chord_tolerance, 0.02);
        assert_eq!(options.curve_chord_angle, 0.45);
        assert_eq!(options.surface_plane_tolerance, 0.03);
        assert_eq!(options.surface_plane_angle, 0.55);
        assert!(!options.match_topology);
        assert_eq!(options.plane_angle, 0.1);
        assert_eq!(options.min_width, 0.2);
        assert_eq!(options.max_width, 1.5);
        assert_eq!(options.curve_chord_max, 0.8);
        assert_eq!(options.shape, 20502);
        assert_eq!(active_subtool_id, 0);
        assert_eq!(scene_subtool_ids, None);
    }

    #[test]
    fn parse_refacet_input_reads_optional_active_subtool_id() {
        let raw = std::ffi::CString::new(
            "C:/Bridge|localhost:8980|56|4|1|0.02|0.45|0.03|0.55|0|0.1|0.2|1.5|0.8|20502|5668244210",
        )
        .unwrap();

        let (_, _, ids, _, active_subtool_id, scene_subtool_ids) =
            parse_refacet_input(raw.as_ptr());

        assert_eq!(ids, vec![56]);
        assert_eq!(active_subtool_id, 5_668_244_210);
        assert_eq!(scene_subtool_ids, None);
    }

    #[test]
    fn refacet_active_delete_requires_single_imported_target() {
        assert!(should_delete_refacet_active_subtool(5_668_244_210, 1));
        assert!(!should_delete_refacet_active_subtool(0, 1));
        assert!(!should_delete_refacet_active_subtool(5_668_244_210, 2));
    }

    #[test]
    fn clear_refacet_state_removes_versioned_and_legacy_zvr_files() {
        let unique = format!("pzb_test_{}", super::unix_ms());
        let root = std::env::temp_dir().join(unique);
        let bridge = root.join("bridge");
        let legacy = root.join("legacy_refacet_state.zvr");
        std::fs::create_dir_all(&bridge).unwrap();
        for name in [
            "refacet_state.zvr",
            "refacet_state_v2.zvr",
            "refacet_state_version.zvr",
        ] {
            std::fs::write(bridge.join(name), b"stale").unwrap();
        }
        std::fs::write(&legacy, b"stale").unwrap();

        let raw =
            std::ffi::CString::new(format!("{}|{}", bridge.display(), legacy.display())).unwrap();
        assert_eq!(clear_refacet_state(raw.as_ptr()).unwrap(), 4);
        assert!(!bridge.join("refacet_state.zvr").exists());
        assert!(!bridge.join("refacet_state_v2.zvr").exists());
        assert!(!bridge.join("refacet_state_version.zvr").exists());
        assert!(!legacy.exists());
        std::fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn incremental_plan_marks_matching_version_changed_when_import_scale_changes() {
        let previous = vec![imported_metadata(10, 3)];
        let current = vec![import_result(10, 3)];

        let plan = build_import_incremental_plan(&previous, &current, 10.0);

        assert_eq!(plan.changed, vec![10]);
        assert!(plan.unchanged.is_empty());
        assert_eq!(plan.import_count(), 1);
    }

    #[test]
    fn old_metadata_defaults_import_scale_to_one() {
        let parsed: ImportedObjectMetadata = serde_json::from_str(
            r#"{"stable_id":10,"version_id":3,"name":"PZB_10_Mesh","goz_path":""}"#,
        )
        .unwrap();

        assert_eq!(parsed.import_scale, 1.0);
    }
    #[test]
    fn incremental_plan_groups_added_changed_unchanged_and_deleted() {
        let previous = vec![
            imported_metadata(10, 3),
            imported_metadata(20, 7),
            imported_metadata(30, 9),
        ];
        let current = vec![
            import_result(10, 3),
            import_result(20, 8),
            import_result(40, 1),
        ];

        let plan = build_import_incremental_plan(&previous, &current, 1.0);

        assert_eq!(plan.unchanged, vec![10]);
        assert_eq!(plan.changed, vec![20]);
        assert_eq!(plan.added, vec![40]);
        assert_eq!(plan.deleted, vec![30]);
        assert_eq!(plan.import_count(), 2);
    }

    #[test]
    fn delete_only_import_removes_empty_goz_object_list() {
        let bridge_dir =
            std::env::temp_dir().join(format!("pzb-object-list-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&bridge_dir);
        std::fs::create_dir_all(&bridge_dir).unwrap();
        let object_list_path = bridge_dir.join("GoZ_ObjectList.txt");
        std::fs::write(&object_list_path, "stale\n").unwrap();

        write_import_object_list(&object_list_path, "", 0).unwrap();

        assert!(!object_list_path.exists());
        let _ = std::fs::remove_dir_all(&bridge_dir);
    }

    #[test]
    fn incremental_import_actions_use_subtool_ids_when_mapped() {
        let bridge_dir =
            std::env::temp_dir().join(format!("pzb-actions-id-hit-{}", super::unix_ms()));
        let _ = std::fs::remove_dir_all(&bridge_dir);
        std::fs::create_dir_all(bridge_dir.join("results")).unwrap();
        let previous = vec![
            imported_metadata_with_subtool_id(26, 1, 5_668_244_210),
            imported_metadata_with_subtool_id(48, 1, 5_668_244_211),
        ];

        write_incremental_import_subtool_actions(&bridge_dir, &[26, 48], &previous).unwrap();

        let action_text = std::fs::read_to_string(
            bridge_dir
                .join("results")
                .join("import_subtool_actions.txt"),
        )
        .unwrap();
        assert_eq!(action_text, "delete_subtool_ids\n5668244210\n5668244211\n");
        let log_text = std::fs::read_to_string(bridge_dir.join("bridge.log")).unwrap();
        assert!(log_text.contains("mode=delete_subtool_ids"));
        let _ = std::fs::remove_dir_all(&bridge_dir);
    }

    #[test]
    fn incremental_import_actions_fall_back_to_stable_ids_when_mapping_missing() {
        let bridge_dir =
            std::env::temp_dir().join(format!("pzb-actions-id-miss-{}", super::unix_ms()));
        let _ = std::fs::remove_dir_all(&bridge_dir);
        std::fs::create_dir_all(bridge_dir.join("results")).unwrap();
        let previous = vec![imported_metadata_with_subtool_id(26, 1, 5_668_244_210)];

        write_incremental_import_subtool_actions(&bridge_dir, &[26, 48], &previous).unwrap();

        let action_text = std::fs::read_to_string(
            bridge_dir
                .join("results")
                .join("import_subtool_actions.txt"),
        )
        .unwrap();
        assert_eq!(action_text, "delete_stable_ids\n26\n48\n");
        let log_text = std::fs::read_to_string(bridge_dir.join("bridge.log")).unwrap();
        assert!(log_text.contains("mode=delete_stable_ids fallback"));
        let _ = std::fs::remove_dir_all(&bridge_dir);
    }

    #[test]
    fn incremental_import_actions_fall_back_to_stable_ids_when_mapping_is_zero() {
        let bridge_dir =
            std::env::temp_dir().join(format!("pzb-actions-id-zero-{}", super::unix_ms()));
        let _ = std::fs::remove_dir_all(&bridge_dir);
        std::fs::create_dir_all(bridge_dir.join("results")).unwrap();
        let previous = vec![
            imported_metadata_with_subtool_id(26, 1, 5_668_244_210),
            imported_metadata_with_subtool_id(48, 1, 0),
        ];

        write_incremental_import_subtool_actions(&bridge_dir, &[26, 48], &previous).unwrap();

        let action_text = std::fs::read_to_string(
            bridge_dir
                .join("results")
                .join("import_subtool_actions.txt"),
        )
        .unwrap();
        assert_eq!(action_text, "delete_stable_ids\n26\n48\n");
        let log_text = std::fs::read_to_string(bridge_dir.join("bridge.log")).unwrap();
        assert!(log_text.contains("mode=delete_stable_ids fallback"));
        let _ = std::fs::remove_dir_all(&bridge_dir);
    }
    #[test]
    fn force_replace_import_actions_use_all_previous_subtool_ids_when_mapped() {
        let bridge_dir =
            std::env::temp_dir().join(format!("pzb-force-actions-id-hit-{}", super::unix_ms()));
        let _ = std::fs::remove_dir_all(&bridge_dir);
        std::fs::create_dir_all(bridge_dir.join("results")).unwrap();
        let previous = vec![
            imported_metadata_with_subtool_id(26, 1, 5_668_244_210),
            imported_metadata_with_subtool_id(48, 1, 5_668_244_211),
        ];

        write_force_replace_import_subtool_actions(&bridge_dir, &previous).unwrap();

        let action_text = std::fs::read_to_string(
            bridge_dir
                .join("results")
                .join("import_subtool_actions.txt"),
        )
        .unwrap();
        assert_eq!(action_text, "delete_subtool_ids\n5668244210\n5668244211\n");
        let log_text = std::fs::read_to_string(bridge_dir.join("bridge.log")).unwrap();
        assert!(log_text.contains("force-replace delete actions mode=delete_subtool_ids"));
        let _ = std::fs::remove_dir_all(&bridge_dir);
    }

    #[test]
    fn force_replace_import_actions_fall_back_when_mapping_is_zero() {
        let bridge_dir =
            std::env::temp_dir().join(format!("pzb-force-actions-id-zero-{}", super::unix_ms()));
        let _ = std::fs::remove_dir_all(&bridge_dir);
        std::fs::create_dir_all(bridge_dir.join("results")).unwrap();
        let previous = vec![
            imported_metadata_with_subtool_id(26, 1, 5_668_244_210),
            imported_metadata_with_subtool_id(48, 1, 0),
        ];

        write_force_replace_import_subtool_actions(&bridge_dir, &previous).unwrap();

        let action_text = std::fs::read_to_string(
            bridge_dir
                .join("results")
                .join("import_subtool_actions.txt"),
        )
        .unwrap();
        assert_eq!(action_text, "delete_old_plasticity\n");
        let log_text = std::fs::read_to_string(bridge_dir.join("bridge.log")).unwrap();
        assert!(log_text.contains("mode=delete_old_plasticity fallback"));
        let _ = std::fs::remove_dir_all(&bridge_dir);
    }

    #[test]
    fn force_replace_import_actions_fall_back_when_previous_is_empty() {
        let bridge_dir =
            std::env::temp_dir().join(format!("pzb-force-actions-empty-{}", super::unix_ms()));
        let _ = std::fs::remove_dir_all(&bridge_dir);
        std::fs::create_dir_all(bridge_dir.join("results")).unwrap();

        write_force_replace_import_subtool_actions(&bridge_dir, &[]).unwrap();

        let action_text = std::fs::read_to_string(
            bridge_dir
                .join("results")
                .join("import_subtool_actions.txt"),
        )
        .unwrap();
        assert_eq!(action_text, "delete_old_plasticity\n");
        let log_text = std::fs::read_to_string(bridge_dir.join("bridge.log")).unwrap();
        assert!(log_text.contains("mode=delete_old_plasticity fallback previous_count=0"));
        let _ = std::fs::remove_dir_all(&bridge_dir);
    }
    #[test]
    fn import_actions_can_explicitly_skip_delete_when_no_ids_exist() {
        let bridge_dir =
            std::env::temp_dir().join(format!("pzb-actions-none-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&bridge_dir);
        std::fs::create_dir_all(bridge_dir.join("results")).unwrap();

        write_import_subtool_actions(&bridge_dir, "none", &[] as &[u32]).unwrap();

        let action_path = bridge_dir
            .join("results")
            .join("import_subtool_actions.txt");
        let action_text = std::fs::read_to_string(&action_path).unwrap();
        assert_eq!(
            action_text,
            "none
"
        );
        assert!(!action_text.contains("delete_ids"));

        write_import_subtool_actions(&bridge_dir, "delete_stable_ids", &[26, 48, 51]).unwrap();
        let action_text = std::fs::read_to_string(&action_path).unwrap();
        assert_eq!(
            action_text,
            "delete_stable_ids
26
48
51
"
        );
        assert!(!action_text.contains("566824"));

        write_import_subtool_actions(&bridge_dir, "delete_subtool_ids", &[5_668_244_210_u64])
            .unwrap();
        let action_text = std::fs::read_to_string(&action_path).unwrap();
        assert_eq!(
            action_text,
            "delete_subtool_ids
5668244210
"
        );
        let _ = std::fs::remove_dir_all(&bridge_dir);
    }

    #[test]
    fn scene_subtool_ids_translate_to_stable_ids() {
        let metadata = BridgeMetadata {
            import_objects: vec![
                imported_metadata_with_subtool_id(10, 1, 5_668_244_210),
                imported_metadata_with_subtool_id(20, 1, 5_668_244_211),
                imported_metadata_with_subtool_id(30, 1, 0),
            ],
            ..BridgeMetadata::default()
        };

        let (has_zbrush, matched_stable_ids) = translate_scene_subtool_ids_for_import(
            &metadata,
            &[5_668_244_211, 9_999, 5_668_244_210, 5_668_244_211],
        );

        assert!(has_zbrush);
        assert_eq!(
            matched_stable_ids,
            std::collections::HashSet::from([10, 20])
        );
    }

    #[test]
    fn scene_subtool_ids_absent_falls_back() {
        let raw = std::ffi::CString::new("C:/Bridge|localhost:8980|normal|0|10,20").unwrap();

        let (_, _, _, has_zbrush, zbrush_stable_ids, scene_subtool_ids) =
            parse_import_input(raw.as_ptr());

        assert!(!has_zbrush);
        assert_eq!(
            zbrush_stable_ids,
            Some(std::collections::HashSet::from([10, 20]))
        );
        assert_eq!(scene_subtool_ids, None);
    }

    #[test]
    fn scene_subtool_ids_none_matched_sets_has_zbrush_false() {
        let metadata = BridgeMetadata {
            import_objects: vec![imported_metadata_with_subtool_id(10, 1, 5_668_244_210)],
            ..BridgeMetadata::default()
        };

        let (has_zbrush, matched_stable_ids) =
            translate_scene_subtool_ids_for_import(&metadata, &[8_888, 9_999]);

        assert!(!has_zbrush);
        assert!(matched_stable_ids.is_empty());
    }

    #[test]
    fn refacet_signature_stable_and_sensitive() {
        let base = RefacetOptions::default();
        assert_eq!(base.signature(), RefacetOptions::default().signature());

        let mut changed = base.clone();
        changed.relative_to_bbox = !changed.relative_to_bbox;
        assert_ne!(base.signature(), changed.signature());

        let mut changed = base.clone();
        changed.curve_chord_tolerance += 0.000_001;
        assert_ne!(base.signature(), changed.signature());

        let mut changed = base.clone();
        changed.curve_chord_angle += 0.000_001;
        assert_ne!(base.signature(), changed.signature());

        let mut changed = base.clone();
        changed.surface_plane_tolerance += 0.000_001;
        assert_ne!(base.signature(), changed.signature());

        let mut changed = base.clone();
        changed.surface_plane_angle += 0.000_001;
        assert_ne!(base.signature(), changed.signature());

        let mut changed = base.clone();
        changed.match_topology = !changed.match_topology;
        assert_ne!(base.signature(), changed.signature());

        let mut changed = base.clone();
        changed.max_sides += 1;
        assert_ne!(base.signature(), changed.signature());

        let mut changed = base.clone();
        changed.plane_angle += 0.000_001;
        assert_ne!(base.signature(), changed.signature());

        let mut changed = base.clone();
        changed.min_width += 0.000_001;
        assert_ne!(base.signature(), changed.signature());

        let mut changed = base.clone();
        changed.max_width += 0.000_001;
        assert_ne!(base.signature(), changed.signature());

        let mut changed = base.clone();
        changed.curve_chord_max += 0.000_001;
        assert_ne!(base.signature(), changed.signature());

        let mut changed = base.clone();
        changed.shape += 1;
        assert_ne!(base.signature(), changed.signature());
    }

    #[test]
    fn should_force_full_refresh_returns_false_for_matching_signatures() {
        assert!(!should_force_full_refresh(true, false, "sig", "sig"));
    }

    #[test]
    fn should_force_full_refresh_returns_true_for_changed_signatures() {
        assert!(should_force_full_refresh(true, false, "sig-a", "sig-b"));
    }

    #[test]
    fn should_force_full_refresh_returns_false_when_previous_is_empty() {
        assert!(!should_force_full_refresh(true, true, "sig-a", "sig-b"));
    }

    #[test]
    fn should_force_full_refresh_returns_false_without_zbrush_subtools() {
        assert!(!should_force_full_refresh(false, false, "sig-a", "sig-b"));
    }

    fn imported_metadata(stable_id: u32, version_id: u32) -> ImportedObjectMetadata {
        ImportedObjectMetadata {
            stable_id,
            version_id,
            name: format!("PZB_{}_Mesh", stable_id),
            original_name: "Mesh".to_owned(),
            goz_path: String::new(),
            import_order: 0,
            zbrush_subtool_id: 0,
            import_scale: 1.0,
        }
    }
    fn imported_metadata_with_subtool_id(
        stable_id: u32,
        version_id: u32,
        zbrush_subtool_id: u64,
    ) -> ImportedObjectMetadata {
        ImportedObjectMetadata {
            zbrush_subtool_id,
            ..imported_metadata(stable_id, version_id)
        }
    }

    fn import_result(stable_id: u32, version_id: u32) -> ImportMeshResult {
        ImportMeshResult {
            mesh: MeshData {
                name: "Mesh".to_owned(),
                positions: Vec::new(),
                indices: Vec::new(),
                sizes: Vec::new(),
            },
            filename: "Mesh".to_owned(),
            stable_id,
            version_id,
        }
    }
}
fn write_ping(
    optional_text_input: *const c_char,
    optional_number_input: c_double,
) -> std::io::Result<()> {
    let bridge_dir = read_c_string(optional_text_input)
        .filter(|value| !value.trim().is_empty())
        .map(PathBuf::from)
        .unwrap_or_else(default_bridge_dir);
    let results_dir = bridge_dir.join("results");
    fs::create_dir_all(&results_dir)?;

    let now_ms = unix_ms();
    let json = format!(
        "{{\n  \"ok\": true,\n  \"operation\": \"rust_dll_ping\",\n  \"unix_ms\": {},\n  \"number_input\": {},\n  \"bridge_dir\": \"{}\"\n}}\n",
        now_ms,
        optional_number_input,
        escape_json(&bridge_dir.to_string_lossy())
    );
    fs::write(results_dir.join("rust_dll_ping.json"), json)?;
    let mut log = OpenOptions::new()
        .create(true)
        .append(true)
        .open(bridge_dir.join("rust_dll_ping.log"))?;
    writeln!(
        log,
        "unix_ms={} number_input={}",
        now_ms, optional_number_input
    )?;
    Ok(())
}

fn write_failure_result(bridge_dir: &Path, error: &str, start: Instant) -> std::io::Result<()> {
    fs::create_dir_all(bridge_dir.join("results"))?;
    let user_message = format!("Send failed. Technical error: {}", error);
    let suggestion = "Check bridge.log and results/send_to_plasticity_native.json.";
    write_last_failure_message(
        bridge_dir,
        "send_to_plasticity_native",
        error,
        &user_message,
        suggestion,
    )?;
    let json = format!(
        "{{\n  \"ok\": false,\n  \"operation\": \"send_to_plasticity_native\",\n  \"elapsed_ms\": {:.3},\n  \"error\": \"{}\",\n  \"user_message\": \"{}\",\n  \"suggestion\": \"{}\"\n}}\n",
        start.elapsed().as_secs_f64() * 1000.0,
        escape_json(error),
        escape_json(&user_message),
        escape_json(suggestion)
    );
    fs::write(
        bridge_dir
            .join("results")
            .join("send_to_plasticity_native.json"),
        json,
    )
}

fn write_import_failure_result(
    bridge_dir: &Path,
    error: &str,
    start: Instant,
) -> std::io::Result<()> {
    fs::create_dir_all(bridge_dir.join("results"))?;
    let error_kind = import_failure_kind(error);
    let user_message = import_failure_user_message(error);
    let suggestion = import_failure_suggestion(error);
    write_last_failure_message(
        bridge_dir,
        "import_from_plasticity_native",
        error,
        &user_message,
        suggestion,
    )?;
    let json = format!(
        "{{\n  \"ok\": false,\n  \"operation\": \"import_from_plasticity_native\",\n  \"elapsed_ms\": {:.3},\n  \"error_kind\": \"{}\",\n  \"error\": \"{}\",\n  \"user_message\": \"{}\",\n  \"suggestion\": \"{}\"\n}}\n",
        start.elapsed().as_secs_f64() * 1000.0,
        escape_json(error_kind),
        escape_json(error),
        escape_json(&user_message),
        escape_json(suggestion)
    );
    fs::write(
        bridge_dir
            .join("results")
            .join("import_from_plasticity_native.json"),
        json,
    )
}

fn last_failure_message_text(
    operation: &str,
    error: &str,
    user_message: &str,
    suggestion: &str,
) -> String {
    let error_line = error.lines().next().unwrap_or(error).trim();
    format!(
        "{}\n{}\nSuggestion: {}\nOperation: {}\n",
        error_line, user_message, suggestion, operation
    )
}

fn write_last_failure_message(
    bridge_dir: &Path,
    operation: &str,
    error: &str,
    user_message: &str,
    suggestion: &str,
) -> std::io::Result<()> {
    let results_dir = bridge_dir.join("results");
    fs::create_dir_all(&results_dir)?;
    fs::write(
        results_dir.join("last_failure_message.txt"),
        last_failure_message_text(operation, error, user_message, suggestion),
    )
}

fn import_failure_user_message(error: &str) -> String {
    match import_failure_kind(error) {
        "connection" => format!("Could not connect to Plasticity server. Technical error: {}", error),
        "no_mesh" => format!("Plasticity is connected, but returned no visible or available mesh objects. Technical error: {}", error),
        "size_limit" => format!("Auto Refacet failed because Plasticity returned a mesh response larger than the plugin WebSocket safety limit. Technical error: {}", error),
        "plasticity_api" => format!("Auto Refacet or Plasticity API failed while Plasticity was reachable. Technical error: {}", error),
        _ => format!("Import failed. Technical error: {}", error),
    }
}

fn import_failure_suggestion(error: &str) -> &'static str {
    match import_failure_kind(error) {
        "connection" => "Start Plasticity, enable the Plasticity server, and confirm port 8980.",
        "no_mesh" => "Disable Auto Refacet to test normal import; if normal import works, inspect Auto Refacet parameters and bridge.log.",
        "size_limit" => "Lower Refacet precision, increase tolerance/chord values, disable overly dense settings, or split the Plasticity object.",
        "plasticity_api" => "Try disabling Auto Refacet. If normal import works, adjust Refacet settings or restart Plasticity before retrying.",
        _ => "Check bridge.log and results/import_from_plasticity_native.json.",
    }
}

fn is_websocket_size_limit_error(error: &str) -> bool {
    error.contains("Space limit exceeded") || error.contains("Message too long")
}

fn refacet_failure_user_message(error: &str) -> String {
    if is_websocket_size_limit_error(error) {
        format!(
            "Refacet failed because Plasticity returned a mesh response larger than the plugin WebSocket safety limit. Lower Refacet precision/increase tolerance or split the Plasticity object. Technical error: {}",
            error
        )
    } else {
        format!("Refacet failed. Technical error: {}", error)
    }
}

fn refacet_failure_suggestion(error: &str) -> &'static str {
    if is_websocket_size_limit_error(error) {
        "Lower Refacet precision, increase tolerance/chord values, disable overly dense settings, or split the Plasticity object before refacet."
    } else {
        "Check bridge.log and retry after fixing the reported Plasticity/ZBrush bridge error."
    }
}

fn write_refacet_failure_result(
    bridge_dir: &Path,
    error: &str,
    start: Instant,
) -> std::io::Result<()> {
    fs::create_dir_all(bridge_dir.join("results"))?;
    let elapsed_ms = start.elapsed().as_secs_f64() * 1000.0;
    let user_message = refacet_failure_user_message(error);
    let suggestion = refacet_failure_suggestion(error);
    write_last_failure_message(
        bridge_dir,
        "refacet_from_plasticity_native",
        error,
        &user_message,
        suggestion,
    )?;
    let json = format!(
        "{{\n  \"ok\": false,\n  \"operation\": \"refacet_from_plasticity_native\",\n  \"elapsed_ms\": {:.3},\n  \"error\": \"{}\",\n  \"user_message\": \"{}\",\n  \"suggestion\": \"{}\"\n}}\n",
        elapsed_ms,
        escape_json(error),
        escape_json(&user_message),
        escape_json(suggestion)
    );
    fs::write(
        bridge_dir
            .join("results")
            .join("refacet_from_plasticity_native.json"),
        json,
    )
}

fn append_log(bridge_dir: &Path, line: &str) -> std::io::Result<()> {
    fs::create_dir_all(bridge_dir)?;
    let mut log = OpenOptions::new()
        .create(true)
        .append(true)
        .open(bridge_dir.join("bridge.log"))?;
    writeln!(log, "{} INFO rust_dll {}", unix_ms(), line)?;
    Ok(())
}

fn read_c_string(ptr: *const c_char) -> Option<String> {
    if ptr.is_null() {
        return None;
    }
    unsafe { CStr::from_ptr(ptr).to_str().ok().map(str::to_owned) }
}

fn default_bridge_dir() -> PathBuf {
    std::env::var_os("PUBLIC")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from(r"C:\Users\Public"))
        .join("Documents")
        .join("ZBrushData2022")
        .join("ZPluginData")
        .join("PlasticityZBrushBridge")
}

fn unix_ms() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_millis())
        .unwrap_or(0)
}

fn escape_json(value: &str) -> String {
    value.replace('\\', "\\\\").replace('"', "\\\"")
}
