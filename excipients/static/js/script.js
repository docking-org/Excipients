var appendAnalog = function ($container, substance) {
    var zincUrl = 'http://zinc15.docking.org/substances/' + substance.short_zinc_id;
    var imageUrl = zincUrl + '.png';
    $container.append(
        $('<div class="col-md-3 thumbnail text-center"></div>')
            .append($('<h4></h4>')
                .append($('<a title="View on ZINC" target="_blank"></a>').attr('href', zincUrl)
                    .text(substance.short_zinc_id)))
            .append($('<h5></h5>')
                .text(substance.preferred_name || '\u00A0'))
            .append($('<a title="View on ZINC"></a>').attr('href', zincUrl)
                .append($('<img/>').attr('src', imageUrl)))
            .append($('<span class="caption"></span>')
                .text(substance.purchasability))
            .append($('<span class="caption"></span>')
        .text(substance.similarity)));
};

var loadPurchasableAnalogs = function (excipient) {
    var $container = $("#zinc-analogs-container"),
        source = "{{ url_for('get_zinc_analogs') }}";

    $container.empty().addClass('loading');

    jQuery.getJSON(source, {'for': excipient.token}, function(substances) {
        $container.removeClass('loading');

        if(substances.length == 0) {
            $container.removeClass(row)
                .append($("<p>")
                    .text("No similary compounds found within Tanimoto 70% in ZINC"));
        } else {
            $.each(substances, function(idx, substance){
                appendAnalog($container, substance);
            });
        }
    });
};

var extractUsageData = function (response) {
    var results = response.results || [],
        dates = ['Dates'],
        counts = ['Usages'],
        bins = {};

    for(var i = 0; i < results.length; i++) {
        var row = results[i],
            date = new Date(parseInt(row.time.slice(0, 4), 10),
                            parseInt(row.time.slice(4, 6), 10),
                            parseInt(row.time.slice(6, 8), 10)),
            label = "" + date.getFullYear() + '-' + date.getMonth(),
            count = row.count;
        if(bins[label] === undefined) {
            bins[label] = dates.length;
            dates.push(label);
            counts.push(0);
        }
        counts[bins[label]] += count;
    }

    return [dates, counts];
};

var buildChart = function (target, response) {
    var data = extractUsageData(response),
        chart = c3.generate({
        bindto: target,
        data: {
            x: 'Dates',
            xFormat: '%Y-%m',
            columns: data
        },
        axis: {
            x: {
                type: 'timeseries',
                tick: {
                    format: '%Y-%m'
                }
            }
        }
    });
    return chart;
};

/*
var buildProducts = function (target, response) {
    var target = $(target);
    var results = response.results || [];
    for(var i = 0; i < results.length; i++) {
        var result = results[i],
            openfda = result.openfda,
            manufacturer = openfda.manufacturer_name || [],
            generic = openfda.generic_name || [],
            route = openfda.route || [],
            brand = openfda.brand_name || [];
        generic = generic.length > 0 ? generic[0].replace(',', ', ') : "";
        brand = brand.length > 0 ? brand[0].replace(',', ', ') : "";
        manufacturer = manufacturer.length > 0 ? manufacturer[0].replace(',', ', ') : "";
        route = route.length > 0 ? route[0].replace(',', ', ') : "";
        if(brand || generic || manufacturer) {
            target.append(
                $("<tr>")
                    .append($("<td>").text(brand + " (" + manufacturer + ")"))
                    .append($("<td>").text(generic + " (" + route + ")"))
            );
        }
    }
};
*/

/*
var loadProductInfo = function(excipient, target) {
    var fdaUrl = "https://api.fda.gov/drug/label.json",
        params = {
            'limit': 100,
            'search': 'effective_time:[19600101 TO 20160106] AND inactive_ingredient:"' + excipient.name + '"'.replace(' ', '+')
        };
    jQuery.getJSON(fdaUrl, params, function (response) {
        buildProducts(target, response);
    });
};
*/
var loadUsageChart = function (excipient, target) {
    var fdaUrl = "https://api.fda.gov/drug/label.json",
        params = {
	    'api_key': 'JJfcHf0nJdi2g4qtXZUNeN9pysKFI7XEoppAvzx0',	
            'count': 'effective_time',
            'search': 'effective_time:[19600101 TO 20170120] AND "' + excipient.name + '"'.replace(' ', '+')
        };

    jQuery.getJSON(fdaUrl, params, function (response) {
        buildChart(target, response);
    });
};
