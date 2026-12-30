require "date"
require "json"
require "time"

def register(params)
  @targets = params.fetch("targets")
  @year = params["year"]
  @pipeline = params.fetch("pipeline")
  @properties = @targets.transform_values do |index|
    JSON.parse(File.read("/templates/#{index}.json")).dig("template", "mappings", "properties")
  end
end

def convert(field, type, raw, row)
  if type == "geo_point"
    lat, lon = %w[latitude longitude].map { |coordinate| Float(row.fetch(coordinate)) }
    raise ArgumentError, field unless lat.between?(-90, 90) && lon.between?(-180, 180)
    return { "lat" => lat, "lon" => lon }
  end
  return nil if field == "nuclear_generation_mwh" && raw.nil?
  raise ArgumentError, field if raw.nil? || raw.empty?

  case type
  when "keyword"
    if field == "source_files"
      parts = JSON.parse(raw)
      raise ArgumentError, field unless parts.is_a?(Array) && parts.length == 3 &&
        parts.all? { |part| part.is_a?(String) && part.match?(/\A[a-z]+_20(?:23|24)\.csv\z/) }
      parts
    else
      raw
    end
  when "date"
    if field == "weather_date"
      raise ArgumentError, field unless Date.iso8601(raw).iso8601 == raw
    else
      raise ArgumentError, field unless Time.iso8601(raw).utc.iso8601 == raw
    end
    raw
  when "boolean"
    raise ArgumentError, field unless %w[true false].include?(raw)
    raw == "true"
  when "byte", "short", "integer"
    raise ArgumentError, field unless raw.match?(/\A-?(?:0|[1-9][0-9]*)\z/)
    value = Integer(raw, 10)
    ranges = { "byte" => -128..127, "short" => -32768..32767, "integer" => -2147483648..2147483647 }
    raise ArgumentError, field unless ranges.fetch(type).cover?(value)
    value
  when "double"
    value = Float(raw)
    raise ArgumentError, field unless value.finite?
    value
  else
    raise ArgumentError, field
  end
end

def validate(doc, kind)
  year = doc.fetch("source_year")
  raise ArgumentError, "source identity" unless doc["region_code"] == "DE" &&
    [2023, 2024].include?(year) && (!@year || @year.to_i == year)
  expected_file = "#{kind.split('-').first}_#{year}.csv"
  if kind == "hourly"
    sources = %w[consumption generation weather].map { |source| "#{source}_#{year}.csv" }
    raise ArgumentError, "source files" unless doc["source_files"] == sources
    raise ArgumentError, "calendar or weather count" unless doc["local_hour"].between?(0, 23) &&
      doc["local_weekday"].between?(1, 7) && doc["local_month"].between?(1, 12) &&
      doc["is_weekend"] == (doc["local_weekday"] >= 6) && doc["weather_location_count"] == 6
  elsif doc["source_file"] != expected_file
    raise ArgumentError, "source file"
  end
  if doc.key?("interval_end_utc")
    seconds = Time.iso8601(doc["interval_end_utc"]) - Time.iso8601(doc["timestamp_utc"])
    raise ArgumentError, "energy interval" unless seconds == 3600
  end
  if doc.key?("location")
    raise ArgumentError, "weather location" unless doc["location_id"].match?(/\A[0-5]\z/) &&
      doc["utc_offset_seconds"] == 3600 && doc["weather_date"].start_with?("#{year}-")
    %w[relative_humidity_2m_pct cloud_cover_pct].each do |field|
      raise ArgumentError, field if doc.key?(field) && !doc[field].between?(0, 100)
    end
  end
  if doc.key?("nuclear_missing_in_source")
    is_missing = doc["nuclear_generation_mwh"].nil?
    raise ArgumentError, "nuclear values" unless doc["nuclear_missing_in_source"] == is_missing &&
      (is_missing ? year == 2024 && doc["nuclear_generation_analytical_mwh"].zero? :
                    doc["nuclear_generation_analytical_mwh"] == doc["nuclear_generation_mwh"])
    if kind == "generation" && ((doc["nuclear_source_token"] == "-") != is_missing)
      raise ArgumentError, "nuclear token"
    end
  end
end

def filter(event)
  raise ArgumentError, "invalid CSV" if (event.get("tags") || []).include?("_csvparsefailure")
  row = event.get("[@metadata][csv]")
  kind = row.fetch("record_type")
  properties = @properties.fetch(kind)
  expected = (properties.keys - ["location"]) + ["record_type"]
  expected += %w[latitude longitude] if properties.key?("location")
  unexpected = row.any? { |key, value| !value.nil? && !expected.include?(key) }
  raise ArgumentError, "unexpected normalized field" if unexpected

  doc = properties.to_h do |field, rule|
    [field, convert(field, rule.fetch("type"), row[field], row)]
  end
  validate(doc, kind)
  identity = [doc["region_code"], doc["location_id"], doc["timestamp_utc"] || doc["weather_date"]].compact.join("|")
  indexed = LogStash::Event.new(doc)
  indexed.remove("@timestamp")
  indexed.remove("@version")
  indexed.set("[@metadata][index]", @targets.fetch(kind))
  indexed.set("[@metadata][document_id]", identity)
  [indexed]
rescue ArgumentError, KeyError, TypeError, NoMethodError, JSON::ParserError
  # Record only the source and routing result, never the processed row or credentials.
  rejected = LogStash::Event.new("pipeline" => @pipeline, "reason" => "invalid normalized record")
  rejected.set("[@metadata][rejected]", true)
  [rejected]
end
