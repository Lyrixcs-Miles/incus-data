<?php
/*
 * Incus Data – contact / enquiry form handler.
 * Sends the form on contact.html to info@incusdata.com, then shows thank-you.html.
 * Requires PHP mail() to be configured on the host (it is on the current incusdata.com server).
 */

$to       = 'info@incusdata.com';
$fromAddr = 'website@incusdata.com';   // must be an address on the incusdata.com domain for good deliverability

if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
	header('Location: contact.html');
	exit;
}

// Honeypot: real visitors never fill this hidden field
if (!empty($_POST['website'])) {
	header('Location: thank-you.html');
	exit;
}

function field($name, $max = 200) {
	$v = isset($_POST[$name]) ? trim((string) $_POST[$name]) : '';
	$v = str_replace(array("\r", "\n", "%0a", "%0d"), ' ', $v);   // no header injection
	return mb_substr(strip_tags($v), 0, $max);
}

$first   = field('first_name');
$last    = field('last_name');
$email   = filter_var(field('email'), FILTER_VALIDATE_EMAIL);
$cell    = field('cell', 40);
$course  = field('course');
$message = isset($_POST['message']) ? mb_substr(strip_tags(trim((string) $_POST['message'])), 0, 5000) : '';

if (!$first || !$email || $message === '') {
	header('Location: contact.html?error=1#contact');
	exit;
}

$subject = 'Website enquiry' . ($course ? " – $course" : '') . " from $first $last";
$body  = "Name:    $first $last\n";
$body .= "Email:   $email\n";
$body .= "Cell:    $cell\n";
$body .= "Course:  $course\n\n";
$body .= "Message:\n$message\n";

$headers  = "From: Incus Data website <$fromAddr>\r\n";
$headers .= "Reply-To: $email\r\n";
$headers .= "Content-Type: text/plain; charset=UTF-8\r\n";

if (mail($to, '=?UTF-8?B?' . base64_encode($subject) . '?=', $body, $headers)) {
	header('Location: thank-you.html');
} else {
	header('Location: contact.html?error=1#contact');
}
exit;
