<?php
// Agent152 DB helper: modes wait|seed|check. Env-only creds, never prints passwords.
$mode = $argv[1] ?? '';
$host = getenv('DB_HOST') ?: '127.0.0.1';
$port = (int)(getenv('DB_PORT') ?: 3306);
$db   = getenv('DB_NAME') ?: 'bugtracker';
$user = getenv('DB_USER') ?: 'root';
$pass = getenv('DB_PASS') ?: '';

function conn($host,$port,$user,$pass,$db=null){
  $m = new mysqli($host,$user,$pass,$db,$port);
  if($m->connect_errno){ return null; }
  $m->set_charset('utf8mb4');
  return $m;
}
if($mode==='wait'){
  for($i=0;$i<90;$i++){
    $m = conn($host,$port,$user,$pass,$db);
    if($m){ echo "DB_READY\n"; $m->close(); exit(0); }
    sleep(2);
  }
  echo "DB_NOT_READY\n"; exit(1);
}
$m = conn($host,$port,$user,$pass,$db);
if(!$m){ echo "DB_CONNECT_FAIL\n"; exit(1); }

if($mode==='seed'){
  $ts = time();
  $mkUser = function($uname,$email,$plain,$level) use($m,$ts){
    $cookie = bin2hex(random_bytes(24));
    $hash = md5($plain);
    $st = $m->prepare("INSERT INTO mantis_user_table (username,realname,email,password,cookie_string,enabled,protected,access_level,last_visit,date_created) VALUES (?,?,?,?,?,1,0,?,?,?)");
    $st->bind_param('sssssiii',$uname,$uname,$email,$hash,$cookie,$level,$ts,$ts);
    if(!$st->execute()){ echo "SEED_USER_FAIL $uname\n"; exit(1); }
    return $m->insert_id;
  };
  $mkProj = function($name,$view) use($m){
    $st = $m->prepare("INSERT INTO mantis_project_table (name,status,enabled,view_state,inherit_global,description) VALUES (?,10,1,?,1,'agent152 seed')");
    $st->bind_param('si',$name,$view);
    if(!$st->execute()){ echo "SEED_PROJ_FAIL $name\n"; exit(1); }
    return $m->insert_id;
  };
  $src = $mkProj('SRC Private',50);   // VS_PRIVATE
  $dst = $mkProj('DST Public',10);    // VS_PUBLIC
  $attacker = $mkUser('attacker152','attacker152@localhost', getenv('ATTACKER_PASS'), 25); // global REPORTER
  $victim   = $mkUser('victim152','victim152@localhost', getenv('VICTIM_PASS'), 10);        // global VIEWER
  $st = $m->prepare("INSERT INTO mantis_project_user_list_table (project_id,user_id,access_level) VALUES (?,?,?)");
  $row = function($p,$u,$l) use($st){ $st->bind_param('iii',$p,$u,$l); if(!$st->execute()){ echo "SEED_ROW_FAIL\n"; exit(1);} };
  $row($dst,$attacker,70); // MANAGER on DST only
  $row($src,$victim,25);   // local member of private SRC only
  echo "SRC_ID=$src\nDST_ID=$dst\nATTACKER_ID=$attacker\nVICTIM_ID=$victim\n";
  exit(0);
}
if($mode==='check'){
  $proj=(int)getenv('CHECK_PROJECT'); $usr=(int)getenv('CHECK_USER');
  $st=$m->prepare("SELECT COUNT(*) FROM mantis_project_user_list_table WHERE project_id=? AND user_id=?");
  $st->bind_param('ii',$proj,$usr); $st->execute(); $st->bind_result($c); $st->fetch();
  echo "COUNT=$c\n"; exit(0);
}
if($mode==='tables'){
  $r=$m->query("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='". $m->real_escape_string($db) ."'");
  $row=$r->fetch_row(); echo "TABLES=".$row[0]."\n"; exit(0);
}
echo "BAD_MODE\n"; exit(1);
