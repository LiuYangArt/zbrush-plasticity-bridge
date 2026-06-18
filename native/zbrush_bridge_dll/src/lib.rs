#![allow(non_snake_case)]
use serde::{Deserialize, Serialize};
use std::ffi::CStr;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::os::raw::{c_char, c_double, c_float};
use std::path::{Path, PathBuf};
use std::time::{Instant, SystemTime, UNIX_EPOCH};
use tungstenite::{connect, Message};

const MESSAGE_PUT_SOME_1: u32 = 31;
const MESSAGE_HANDSHAKE_1: u32 = 100;
const DEFAULT_PUT_OPTIONS: u64 = 1 | (1 << 9);

#[derive(Debug)]
struct MeshData {
    name: String,
    positions: Vec<f32>,
    indices: Vec<u32>,
    sizes: Vec<u32>,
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
            let _ = write_failure_result(&bridge_dir, &error.to_string(), start);
            let _ = append_log(
                &bridge_dir,
                &format!("send_to_plasticity failed error={}", error),
            );
            -1.0
        }
        Err(_) => -2.0,
    }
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

fn put_mesh(
    server: &str,
    mesh: &MeshData,
    filename: &str,
    existing_stable_id: u32,
) -> Result<(u32, u32), Box<dyn std::error::Error>> {
    let (mut socket, _) = connect(format!("ws://{}", server))?;
    let mut message_id = 0_u32;
    send_message(&mut socket, MESSAGE_HANDSHAKE_1, &[], &mut message_id)?;
    let response = recv_binary(&mut socket)?;
    let (msg_type, _, mut offset) = read_header(&response)?;
    if msg_type != MESSAGE_HANDSHAKE_1 {
        return Err(format!("Unexpected handshake response type: {}", msg_type).into());
    }
    let count = read_u32(&response, &mut offset)?;
    for _ in 0..count {
        let _ = read_u32(&response, &mut offset)?;
    }

    let payload = build_put_some_payload(mesh, filename, existing_stable_id);
    send_message(&mut socket, MESSAGE_PUT_SOME_1, &payload, &mut message_id)?;
    let response = recv_binary(&mut socket)?;
    decode_put_some_result(&response)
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

fn send_message(
    socket: &mut tungstenite::WebSocket<tungstenite::stream::MaybeTlsStream<std::net::TcpStream>>,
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

fn recv_binary(
    socket: &mut tungstenite::WebSocket<tungstenite::stream::MaybeTlsStream<std::net::TcpStream>>,
) -> Result<Vec<u8>, Box<dyn std::error::Error>> {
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

fn read_str(message: &[u8], offset: &mut usize) -> Result<String, Box<dyn std::error::Error>> {
    let length = read_u32(message, offset)? as usize;
    if *offset + length > message.len() {
        return Err("Unexpected end of Plasticity response while reading string".into());
    }
    let raw = &message[*offset..*offset + length];
    *offset += length + ((4 - (length % 4)) % 4);
    Ok(String::from_utf8(raw.to_vec())?)
}

fn push_u32(buffer: &mut Vec<u8>, value: u32) {
    buffer.extend_from_slice(&value.to_le_bytes());
}

fn push_str(buffer: &mut Vec<u8>, value: &str) {
    let raw = value.as_bytes();
    push_u32(buffer, raw.len() as u32);
    buffer.extend_from_slice(raw);
    let padding = (4 - (raw.len() % 4)) % 4;
    buffer.extend(std::iter::repeat(0).take(padding));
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
    let json = format!(
        "{{\n  \"ok\": false,\n  \"operation\": \"send_to_plasticity_native\",\n  \"elapsed_ms\": {:.3},\n  \"error\": \"{}\"\n}}\n",
        start.elapsed().as_secs_f64() * 1000.0,
        escape_json(error)
    );
    fs::write(
        bridge_dir
            .join("results")
            .join("send_to_plasticity_native.json"),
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
