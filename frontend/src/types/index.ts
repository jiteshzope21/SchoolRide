export type UserRole = 'SCHOOL_ADMIN' | 'DRIVER' | 'PARENT';
export type AccountStatus = 'ACTIVE' | 'PENDING_ACTIVATION' | 'INACTIVE' | 'SUSPENDED';
export type OperationalStatus = 'ACTIVE' | 'INACTIVE' | 'MAINTENANCE';
export type GPSSourceType = 'HARDWARE' | 'HARDWARE_DEVICE' | 'DRIVER_MOBILE' | 'SIMULATED';
export type RouteType = 'MORNING_PICKUP' | 'AFTERNOON_DROP' | 'SPECIAL_ROUTE';
export type TripType = 'MORNING_PICKUP' | 'AFTERNOON_DROP';
export type TripStatus = 'SCHEDULED' | 'READY' | 'IN_PROGRESS' | 'PAUSED' | 'COMPLETED' | 'CANCELLED' | 'INTERRUPTED';
export type AttendanceStatus = 'EXPECTED' | 'NOT_EXPECTED' | 'BOARDED' | 'DROPPED_OFF' | 'ABSENT' | 'NOT_BOARDED' | 'EXCEPTION';
export type RouteDeviationStatus = 'NORMAL' | 'POSSIBLE_DEVIATION' | 'DEVIATED' | 'RECOVERED';
export type ETAMode = 'LIVE_GPS' | 'ROUTING_PROVIDER' | 'APPROXIMATE_FALLBACK' | 'UNAVAILABLE';

export interface LatLng {
  lat: number;
  lng: number;
}

export interface UserMe {
  id: string;
  school_id: string;
  school_name?: string;
  role: UserRole;
  full_name: string;
  email?: string;
  mobile_number?: string;
  account_status: AccountStatus;
  must_change_password: boolean;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface DashboardStats {
  total_students: number;
  total_parents: number;
  total_drivers: number;
  total_vehicles: number;
  active_vehicles: number;
  available_vehicles: number;
  total_routes: number;
  students_allocated: number;
  students_unallocated: number;
  drivers_unassigned: number;
  vehicles_unassigned: number;
}

export interface Student {
  id: string;
  school_id: string;
  admission_number: string;
  full_name: string;
  class_name: string;
  division: string;
  date_of_birth?: string;
  parent_ids: string[];
  residential_address: string;
  home_location?: LatLng;
  transportation_status: 'REQUIRED' | 'NOT_REQUIRED';
  preferred_pickup_note?: string;
  preferred_drop_note?: string;
  account_status: AccountStatus;
  allocation_summary?: {
    allocation_id: string;
    vehicle_id: string;
    vehicle_registration?: string;
    morning_route_id?: string;
    afternoon_route_id?: string;
  };
  parents_summary: Array<{ id: string; full_name: string; mobile_number: string; email?: string }>;
}

export interface Parent {
  id: string;
  user_id: string;
  school_id: string;
  full_name: string;
  mobile_number: string;
  email?: string;
  relationship?: string;
  secondary_guardian_contact?: string;
  emergency_contact?: string;
  verified: boolean;
  account_status: AccountStatus;
  must_change_password: boolean;
  invitation_status?: string;
  linked_student_ids: string[];
  linked_students_summary: Array<{
    id: string;
    admission_number: string;
    full_name: string;
    class_name: string;
    division: string;
  }>;
}

export interface Driver {
  id: string;
  user_id: string;
  school_id: string;
  full_name: string;
  mobile_number: string;
  email?: string;
  emergency_contact: string;
  license_number: string;
  license_expiry: string;
  address?: string;
  assigned_vehicle_id?: string;
  assigned_vehicle_summary?: {
    id: string;
    registration_number: string;
    vehicle_type: string;
    capacity: number;
  };
  availability_status: string;
  account_status: AccountStatus;
  must_change_password: boolean;
}

export interface Vehicle {
  id: string;
  school_id: string;
  registration_number: string;
  vehicle_type: string;
  capacity: number;
  manufacturer?: string;
  model?: string;
  assigned_driver_id?: string;
  assigned_driver_summary?: {
    id: string;
    full_name: string;
    mobile_number: string;
    license_number: string;
  };
  gps_tracking_source: GPSSourceType;
  gps_device_id?: string;
  gps_device_summary?: {
    id: string;
    manufacturer?: string;
    model?: string;
    device_identifier: string;
    protocol?: string;
    status: string;
  };
  operational_status: OperationalStatus;
  allocated_student_count: number;
}

export interface RouteStop {
  id: string;
  school_id: string;
  route_id: string;
  stop_name: string;
  address: string;
  location: LatLng;
  sequence_number: number;
  geofence_radius_meters: number;
  stop_type: string;
}

export interface RouteItem {
  id: string;
  school_id: string;
  route_name: string;
  route_type: RouteType;
  starting_location_name: string;
  starting_location: LatLng;
  school_destination?: LatLng;
  ordered_stop_ids: string[];
  stops: RouteStop[];
  assigned_vehicle_id?: string;
  assigned_vehicle_summary?: { id: string; registration_number: string; capacity: number };
  assigned_driver_id?: string;
  assigned_driver_summary?: { id: string; full_name: string; mobile_number: string };
  estimated_distance_meters: number;
  estimated_duration_seconds: number;
  polyline_coordinates: [number, number][];
  routing_provider?: string;
  is_approximate_route: boolean;
  status: OperationalStatus;
}

export interface Allocation {
  id: string;
  school_id: string;
  student_id: string;
  student_summary?: { id: string; admission_number: string; full_name: string; class_name: string; division: string };
  vehicle_id: string;
  vehicle_summary?: { id: string; registration_number: string; capacity: number };
  morning_route_id?: string;
  morning_route_summary?: { id: string; route_name: string };
  morning_stop_id?: string;
  morning_stop_summary?: { id: string; stop_name: string };
  afternoon_route_id?: string;
  afternoon_route_summary?: { id: string; route_name: string };
  afternoon_stop_id?: string;
  afternoon_stop_summary?: { id: string; stop_name: string };
  allocation_status: 'ACTIVE' | 'INACTIVE';
  effective_date?: string;
}

export interface SchoolSettings {
  id: string;
  name: string;
  address: string;
  contact_number: string;
  transport_contact: string;
  location: LatLng;
  academic_year: string;
  configuration: {
    working_days: string[];
    default_geofence_radius_meters: number;
    default_gps_source: GPSSourceType;
    allow_driver_multiple_vehicles: boolean;
    expose_driver_contact_to_parents: boolean;
  };
}

export interface Trip {
  id: string;
  school_id: string;
  vehicle_id: string;
  vehicle_summary?: {
    id: string;
    registration_number: string;
    vehicle_type: string;
    capacity: number;
    gps_tracking_source?: string;
  };
  driver_id: string;
  driver_summary?: { id: string; full_name: string; mobile_number: string };
  route_id: string;
  route_summary?: { id: string; route_name: string; route_type: string; stop_count: number };
  trip_type: TripType;
  scheduled_date: string;
  scheduled_start_time: string;
  expected_completion_time?: string;
  actual_start_time?: string;
  actual_completion_time?: string;
  status: TripStatus;
  deviation_status: RouteDeviationStatus;
  arrived_stop_ids: string[];
  completed_stop_ids: string[];
  current_stop_id?: string;
  upcoming_stop_id?: string;
  attendance_summary?: { expected: number; boarded: number; dropped_off: number; absent: number; total: number };
}

export interface TripAttendance {
  id: string;
  school_id: string;
  trip_id: string;
  student_id: string;
  student_name: string;
  admission_number?: string;
  class_name?: string;
  division?: string;
  stop_id?: string;
  stop_name?: string;
  stop_address?: string;
  status: AttendanceStatus;
  boarded_at?: string;
  dropped_off_at?: string;
  marked_at?: string;
  note?: string;
}

export interface TripETA {
  trip_id: string;
  vehicle_id: string;
  eta_mode: ETAMode;
  next_stop_id?: string;
  next_stop_name?: string;
  next_stop_eta_seconds?: number;
  remaining_trip_seconds?: number;
  stops?: Array<{
    stop_id: string;
    stop_name: string;
    sequence_number: number;
    eta_seconds?: number;
    status: string;
  }>;
  calculated_at: string;
  note?: string;
}

export interface LiveFleetVehicle {
  vehicle_id: string;
  registration_number: string;
  vehicle_type: string;
  capacity: number;
  operational_status: string;
  assigned_driver?: { id: string; full_name: string; mobile_number: string };
  active_trip?: {
    id: string;
    trip_type: TripType;
    status: TripStatus;
    scheduled_date: string;
    scheduled_start_time: string;
    route_id: string;
    route_name?: string;
  };
  live_location?: {
    latitude: number;
    longitude: number;
    speed: number;
    heading?: number;
    accuracy?: number;
    source_type: GPSSourceType;
    recorded_at: string;
    is_stale: boolean;
    is_simulated: boolean;
  };
  gps_connection_status: 'LIVE' | 'STALE' | 'UNAVAILABLE';
  marker_state: 'MOVING' | 'STATIONARY' | 'GPS_UNAVAILABLE' | 'ROUTE_DEVIATION' | 'TRIP_COMPLETED';
  deviation_status: RouteDeviationStatus;
  next_stop?: { id: string; stop_name: string; sequence_number: number };
  eta?: TripETA;
  route_polyline: [number, number][];
  is_approximate_route: boolean;
}
