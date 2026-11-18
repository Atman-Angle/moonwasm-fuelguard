///|
fn valid_sha256(text : String) -> Bool {
  if text.length() != 64 {
    return false
  }
  for char in text {
    if !(char >= '0' && char <= '9') && !(char >= 'a' && char <= 'f') {
      return false
    }
  }
  true
}

///|
fn complete_instrumentation(
  details : Map[String, Json],
  passes : Array[Json],
  codegen : @core.CodegenLayout,
) -> Bool {
  let stages = [Json("FuelPass"), Json("GrowthPass")]
  let profile = match details.get("profile") {
    Some(Json::String("production-v1" as profile)) => {
      stages.push(Json("StackPass"))
      profile
    }
    Some(Json::String("fuel-growth-v1" | "legacy" as profile)) => profile
    _ => return false
  }
  if passes != stages {
    return false
  }
  let stack_model = match details.get("stack_model") {
    Some(Json::String(version)) =>
      profile != "legacy" && version == @core.stack_model_version
    Some(Json::Null) => profile == "legacy"
    _ => false
  }
  details.get("fuel_model") == Some(Json(@core.fuel_v1_version)) &&
  details.get("growth_model") == Some(Json(@core.GROWTH_MODEL_VERSION)) &&
  details.get("diagnostics_abi") == Some(Json(@core.diagnostics_abi_version)) &&
  (codegen is @core.P0 || profile == "production-v1") &&
  stack_model &&
  details.get("config") is Some(Json::Object(config)) &&
  config.get("fuel") is Some(Json::String(_)) &&
  config.get("allowed_imports") is Some(Json::Array(_)) &&
  config.get("max_stack_units") is Some(Json::String(_) | Json::Null) &&
  config.get("max_call_depth") is Some(Json::String(_) | Json::Null) &&
  config.get("max_memory_pages") is Some(Json::Number(_, ..) | Json::Null) &&
  config.get("max_table_elements") is Some(Json::Number(_, ..) | Json::Null) &&
  details.get("appended") is Some(Json::Object(appended)) &&
  appended.get("types") is Some(Json::Object(_)) &&
  appended.get("functions") is Some(Json::Object(_)) &&
  appended.get("globals") is Some(Json::Object(_)) &&
  appended.get("locals") is Some(Json::Array(_)) &&
  appended.get("exports") is Some(Json::Array(_)) &&
  appended.get("custom_sections") is Some(Json::Array(_)) &&
  details.get("features") is Some(Json::Object(features)) &&
  features.get("memory_count") is Some(Json::Number(_, ..)) &&
  features.get("table_count") is Some(Json::Number(_, ..)) &&
  features.get("tables") is Some(Json::Array(_)) &&
  features.get("has_start") is Some(Json::True | Json::False) &&
  features.get("has_multi_value_signature") is Some(Json::True | Json::False) &&
  features.get("declared_value_types") is Some(Json::Array(_)) &&
  features.get("function_body_opcodes") is Some(Json::Array(_)) &&
  details.get("sites") is Some(Json::Array(_))
}

///|
fn verify_delivery_manifest(
  wasm : Bytes,
  manifest : Bytes,
) -> Result[Unit, String] {
  let json = @json.parse(@utf8.decode(manifest), reject_duplicate_keys=true) catch {
    error => return Err("invalid manifest JSON: \{error}")
  }
  guard json is Json::Object(fields) &&
    fields.get("schema") == Some(Json(MANIFEST_SCHEMA)) else {
    return Err("missing or unsupported manifest schema")
  }
  guard fields.get("input_sha256") is Some(Json::String(input_hash)) &&
    valid_sha256(input_hash) &&
    fields.get("output_sha256") is Some(Json::String(output_hash)) &&
    valid_sha256(output_hash) &&
    fields.get("tool_version") is Some(Json::String(version)) &&
    version != "" &&
    fields.get("passes") is Some(Json::Array(passes)) &&
    fields.get("instrumentation") is Some(Json::Object(details)) else {
    return Err("incomplete manifest")
  }
  let codegen = match details.get("codegen") {
    Some(Json::String(version)) if version == @core.BUILTIN_CODEGEN_VERSION =>
      @core.P0
    Some(Json::String(version)) if version == @core.SHARED_CODEGEN_VERSION =>
      @core.P1
    Some(Json::String(version)) if version == @core.HYBRID_CODEGEN_VERSION =>
      @core.P2
    Some(Json::String(version)) if version == @core.PREFIX_CODEGEN_VERSION =>
      @core.P2Prefix
    _ => return Err("incomplete manifest")
  }
  if !complete_instrumentation(details, passes, codegen) {
    return Err("incomplete manifest")
  }
  if sha256_hex(wasm) != output_hash {
    return Err("Wasm SHA-256 does not match manifest output_sha256")
  }
  let profile = match details.get("profile") {
    Some(Json::String("production-v1")) => @core.ProductionV1
    Some(Json::String("fuel-growth-v1")) => @core.FuelGrowthV1
    _ => @core.Legacy
  }
  @core.verify_builtin_artifact(wasm, profile, codegen~).map_err(fn(error) {
    error.message()
  })
}

///|
async fn read_delivery_file(path : String, input_limit? : Int64) -> Bytes {
  if @aio.kind(path) != @aio.Regular {
    raise DeliveryError("expected a regular file")
  }
  let file = @aio.open(path, mode=ReadOnly)
  defer file.close()
  let size = file.size()
  if input_limit is Some(limit) && size > limit {
    raise DeliveryError("module bytes \{size} exceeds input limit \{limit}")
  }
  if file.kind() != @aio.Regular || size < 0L || size > 2_147_483_647L {
    raise DeliveryError("expected a regular file of representable size")
  }
  let bytes = file.read_exactly_at(size.to_int(), position=0L)
  if file.size() != size {
    raise DeliveryError("file size changed during verification")
  }
  bytes
}

///|
fn verify_read_error(role : String, path : String, error : Error) -> Int32 {
  let message = match error {
    DeliveryError(message) => message
    other => "\{other}"
  }
  println("instrument: failed to read \{role} '\{path}': \{message}")
  2
}

///|
async fn verify_delivery_command(args : Array[String]) -> Int32 noraise {
  guard args is ["verify", wasm_path, "--report", manifest_path] else {
    println(
      "instrument: usage: instrument verify <out.wasm> --report <manifest.json>",
    )
    return 2
  }
  let manifest = read_delivery_file(manifest_path) catch {
    error => return verify_read_error("manifest", manifest_path, error)
  }
  let wasm = read_delivery_file(wasm_path) catch {
    error => return verify_read_error("Wasm", wasm_path, error)
  }
  match verify_delivery_manifest(wasm, manifest) {
    Ok(_) => {
      println("verified '\{wasm_path}' against '\{manifest_path}'")
      0
    }
    Err(error) => {
      println("instrument: \{error}")
      2
    }
  }
}
