// place any jQuery/helper plugins in here, instead of separate, slower script files.
jQuery.fn.jsmeSmilesFieldEditor = function (jsmeElementId) {
    var options = arguments[1] || {};
    var jsmeApplet = null;
    var jsmeContainer = $("#"+jsmeElementId);
    var jsmeSmiles = $(this);

    var initialStructure = options['initialStructure'] || '';
    var convertSmilesToMolFileUrl = options['convertStructureUrl'];
    var delaySmilesRequest = options['keypressDelay'] || 250;

    var smilesConvertRequest = null;
    var pendingRequest = null;
    var previous = null;
    var pendingLoad = false;

    var abortSmilesConvertRequest = function () {
        if(smilesConvertRequest !== null) {
            smilesConvertRequest.abort();
            smilesConvertRequest = null;
            return true;
        } else {
            return false;
        }
    };

    var abortPendingSmilesConvertRequest = function () {
        if(pendingRequest !== null) {
            window.clearTimeout(pendingRequest);
            pendingRequest = null;
            previous = null;
            return true;
        } else {
            return false;
        }
    };

    var resizeJsmeAppletToParent = function () {
        var parent = jsmeContainer.parent();
        var newWidth = parent.width();
        var newHeight = newWidth * (3/4);
        jsmeApplet.setSize(newWidth + "px", newHeight + "px");
    };

    var abortConversionRequest = function () {
        abortSmilesConvertRequest();
        abortPendingSmilesConvertRequest();
    };

    var setSmiles = function (smiles) {
        abortConversionRequest();
        if(jsmeApplet !== null && smiles != jsmeApplet.smiles() && smiles !== previous) {
            previous = smiles;
            smilesConvertRequest = $.ajax(convertSmilesToMolFileUrl, {
                'cache': true,
                'dataType': 'text',
                'data': {
                    'from': smiles,
                    'to': 'sdf',
                    'coords': '2D',
                    'onfail': 'empty'
                },
                'success': function(data) {
                    pendingRequest = null;
                    smilesConvertRequest = null;
                    if(data) {
                        pendingLoad = true;
                        jsmeApplet.readMolFile(data);
                        pendingLoad = false;
                    }

                }
            });
        }
    };

    var getSmiles = function () {
        return jsmeApplet ? jsmeApplet.smiles() : null;
    };

    var updateAppletFromSmilesEvent = function () {
        setSmiles(jsmeSmiles.val());
    };

    var updateAppletFromSmilesEventDelayed = function () {
        abortPendingSmilesConvertRequest();
        pendingRequest = setTimeout(updateAppletFromSmilesEvent, delaySmilesRequest);
    };

    jsmeSmiles.change(updateAppletFromSmilesEvent);
    jsmeSmiles.keyup(updateAppletFromSmilesEventDelayed);
    jsmeSmiles.click(updateAppletFromSmilesEvent);

    window.jsmeOnLoad = function() {
        jsmeApplet = new JSApplet.JSME(jsmeElementId, {
            "options" : "query,hydrogens,star,smarts,canonize"
        });

        jsmeApplet.setAfterStructureModifiedCallback(function(event) {
            if(!pendingLoad) {
                jsmeSmiles.val(event.src.smiles());
            }
        });

        $(window).resize(resizeJsmeAppletToParent);

        resizeJsmeAppletToParent();
        if(initialStructure) {
            jsmeSmiles.val(initialStructure);
            jsmeSmiles.change();
        }
    };

    return {
        'jsme': jsmeApplet,
        'setSmiles': setSmiles,
        'getSmiles': getSmiles,
        'update': updateAppletFromSmilesEvent,
        'abort': abortConversionRequest
    };
};
